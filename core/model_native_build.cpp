/* The scheduling of the native builds (W914, moved out of model_native.cpp): when a build starts and is taken (NativeBuild,
   pending_build, thread_build, take_tiny, take_programs, take_jacobian: the tiers of W821 and W895), the detached compile threads
   and their locks (start_build, taken), and the placement of compiled code in the Model (place_programs, place_jacobian). The
   translation (the Generator, the IR and what it writes into the programs) stays in model_native.cpp, which makes a build and
   hands it here through model_native_internal.h; compile_programs and make_jacobian call the functions below. What runs on the
   core thread and what on a build's own thread is said at each function. */
#include "model_native.h"
#include "model_native_internal.h"
#include "expr.h"
#include "expr_ir.h"
#include "expr_program.h"
#include "model.h"
#include "model_options.h"
#include "native_code.h"
#include "xpp_error.h"
#include "xpp_globals.h"
#include "xpp_log.h"
#include "xpp_mem.h"
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <memory>
#include <new>
#include <string>
#include <string_view>
#include <thread>
#include <utility>
#include <vector>

namespace xpp {
bool spare_processor() { return program.physical_threads()>1; }
/* two processors beyond the core thread's: TinyCC's and MIR's compiles both run at once, MIR's due at once (W895) */
bool two_spare_processors() { return program.physical_threads()>2; }

namespace {
/* The tiers (W821). TinyCC compiles a model's code at once, on the core thread (compile_programs, make_jacobian), and a run starts
   on it: the work it does is counted in the IR nodes each call evaluates (ParserState::native_work: the programs', the right-hand
   side's and the exact Jacobian's, the module functions they call included). MIR's build follows (pending_build): with a processor to
   spare it starts on its thread at once and takes over at the next right-hand side; with none, the thread and the run would share
   one CPU, so the run pays for the compile, and the build is due once the work already done in TinyCC's code is worth the compile
   (ski-rental: the cost of waiting is what the run has already spent, so a run that ends sooner never pays more than twice
   what it would have, and one that does not end pays the compile once). The compile's cost is estimated from the module's size,
   the nodes its code holds (IrSize::emitted) and MIR's set-up (MIR_SET_UP_NODES); the work done is counted in node evaluations,
   so the due count is NATIVE_EVALUATIONS_PER_NODE of them for each node of the code.
   Measured (W821, instructions on one pinned CPU, `taskset -c 2`, `TMPDIR` empty): MIR's compile costs 39-76 k instructions a node
   of the code, set-up included (clustor 39 k of 18 k nodes, mu26 46 k of 1.5 k, kuramot100 76 k of 1.9 k, lecar 67 k of 104, izh
   68 k of 44), and a node evaluation of TinyCC's code 6.6-12 (mu26 6.6, lecar 8, clustor 9.4, izh 12; the integrator's own work
   included), so the break-even is some 45 k / 6.6 = 6800 evaluations a node; W821's 10000 kept mu26's run of 10 M evaluations, which
   ends at 60% of the break-even, from starting a compile that would cost it 60% more than the whole run. What the ratio does
   not see is the saving MIR's code makes a node, from 0.8 instructions (mu26) to 13 (lecdiff1600): at 10000 the long runs that
   save most started their compile after 3 M evaluations (lecdiff) or 17-21 M (mu26, kuramot100), 0.5% to 9% of their runs, and
   20000 doubles both.
   A model whose evaluations are mostly outside its nodes (clustor's networks: MIR saves 0.4 M of 3.9 M instructions per time unit of
   500) never repays a compile of 0.64 G: at 10000 a node it started 6% before the end of python/clustor-dopri8's run (2.76 G
   instructions, 2.13 G without; W841, #922), so 20000 (2.13 G; the other models of the batch move 0-2%: lecdiff200 316 to 321 M,
   mu26 2605 to 2614 M, kuramot100 27.96 to 27.99 G, lecar, amari and screen/clustor none).
   Without TinyCC's code (the interpreter runs until MIR is ready) the rule before W821 holds (W717, W817): a processor to spare
   starts the build after INTERPRETED_OPS_BEFORE_BUILD interpreted instructions; none, after INTERPRETED_OPS_PER_NODE_BEFORE_BUILD
   ops a node (measured on one pinned CPU, instructions at once / 100 / 400 / 1500 ops a node: lecdiff1600 7.25 / 7.32 / 7.50 /
   8.13 G, mu26 141 / 146 / 160 / 209 M, lecdiff200 447 / 456 / 477 / 558 M, izh_2003_rs 16.2 / 16.4 / 17.0 / 19.3 M, lecar 19.5 /
   19.7 / 20.3 / 22.6 M).
   W895, with a processor to spare: TinyCC compiles on a thread of its own (the programs' build and the exact Jacobian's, from a copy
   of the module; TinyCC's compiles run one at a time, xpp_tcc.cpp's `compiling`), and the run starts on the interpreter, whose first
   right-hand sides are interpreted until the code is taken (take_programs, take_jacobian: the take-over MIR's code has). MIR's build is
   due at once with two processors to spare beyond the core's, and once TinyCC's code is in use with one. MIR's code is never replaced
   by TinyCC's: a TinyCC result that is ready after MIR's is dropped, and a run on threads (native_ready) keeps TinyCC's code, dropping
   MIR's build. Measured with perf stat (5 runs, the first row by a one-step run, the whole run as the model has it): with 2 to 8 cores
   izh_2003_rs's first row 2.2-2.4 ms becomes 1.8-1.9 ms and kuramot100's 4.3-4.6 ms becomes 2.8-3.3 ms (the whole runs stay within
   1-4% either way). The instructions of all threads grow with the compiles (lecar 20.3 to 22.4 M on 8 cores). The chain keeps
   master's slots: TinyCC's build heads native_build and jacobian.build, MIR's is its next. With one CPU the instructions match
   master's within 0.02% (perf stat on one pinned CPU), the values bit for bit the same. */
constexpr std::uint64_t INTERPRETED_OPS_BEFORE_BUILD=1000000;
constexpr std::uint64_t INTERPRETED_OPS_PER_NODE_BEFORE_BUILD=100;
constexpr std::uint64_t NATIVE_EVALUATIONS_PER_NODE=20000;
/* MIR's context, generator and code region, as the compile of this many nodes (measured: izh's compile of 44 nodes costs 3 M, lecdiff's of 158 costs 9 M) */
constexpr std::uint64_t MIR_SET_UP_NODES=150;
constexpr std::uint64_t NO_WORK_DUE=std::numeric_limits<std::uint64_t>::max();


std::string_view compiler_name(native::Compiler compiler) { return compiler==native::Compiler::TinyCC?"TinyCC":"MIR"; }

/* the build's thread, detached (a run with no processor to spare waits for it in `taken`): it reads the module the build holds and writes only the build's result, then
   says so; an allocation it cannot make ends the program as one on the core thread would, since no exception
   may leave a thread. A run that ends first leaves it to end with the process, so the rule for it, and for any thread the core
   leaves running at exit() (xpp_http's, the stdin reader), is that it touches only what it owns through its own
   reference or what is never destroyed (xpp_mir.cpp `compiling`, NativeBuild::finish): no static object of a library, and no std::atomic wait or
   notify, whose waiter pool is one (W837). */
void start_build(const SessionParts &s, std::shared_ptr<NativeBuild> build)
{
    build->started=true;
    log(XPP_LOG_INFO,"{} compiles {} nodes on a thread, after {} interpreted instructions and {} native node evaluations\n",compiler_name(build->compiler),build->ir.nodes.size(),s.parser.interpreted_ops,s.parser.native_work);
    std::thread([build=std::move(build)]() mutable noexcept {
        try {
            build->result=native::Code::compile(build->ir,build->compiler,build->place);
        } catch (const std::bad_alloc &) {
            out_of_memory("the model's native code");
        }
        build->finish();
        build.reset(); /* the compiled code goes here when the Model went first */
    }).detach();
}

/* The build once its thread is done, with its result: started when it is due (now, when waiting) and taken when
   it has finished (waited for, when waiting), else null. Taken, it is no longer pending. */
std::shared_ptr<NativeBuild> taken(const SessionParts &s, std::shared_ptr<NativeBuild> &pending, bool wait)
{
    if (!pending) return nullptr;
    if (!pending->started) {
        if (!wait && !pending->needs_attention(s.parser.interpreted_ops,s.parser.native_work)) return nullptr;
        start_build(s,pending);
        /* W895: with two processors to spare, MIR's build behind TinyCC's head starts beside it, both due at once */
        if (pending->next && !pending->next->started && two_spare_processors()) start_build(s,pending->next);
        wait=wait||!spare_processor(); /* with no processor to spare the run waits for its compile */
    }
    if (!wait && !pending->finished.load(std::memory_order_acquire)) return nullptr;
    const std::shared_ptr<NativeBuild> build=std::move(pending);
    build->wait_finished(); /* blocks until the thread says it is done; no busy wait */
    return build;
}

/* a compile that failed (MIR's, or TinyCC's placed): logged once with its place; the code in use stays, and with none the
   programs are interpreted (rhs_impurity says why) */
void compile_failed(const SessionParts &s, const Error &error)
{
    Model &m=s.model();
    log(XPP_LOG_WARN,"{}\n",error.text());
    if (m.native_program) return;
    for (const auto &entry:model_programs(m)) {entry.code->compiled=false;entry.code->native=nullptr;}
    m.rhs_impurity=error.text();
}

/* TinyCC's build at the head of a slot (W895), taken when it is done: its code placed by `place` unless MIR's, the next, is ready
   already (MIR's code is never replaced by TinyCC's), its error logged once with its place; MIR's build is then the slot's, due
   once TinyCC's code is in use, as it is after TinyCC's compile on the core thread */
template <typename Place>
void take_tiny(const SessionParts &s, std::shared_ptr<NativeBuild> &slot, bool wait, std::string_view what, Place place)
{
    if (!slot || slot->compiler!=native::Compiler::TinyCC) return;
    const std::shared_ptr<NativeBuild> tiny=taken(s,slot,wait);
    if (!tiny) return;
    const std::shared_ptr<NativeBuild> mir=tiny->next;
    slot=mir;
    if (!tiny->result) return log(XPP_LOG_WARN,"{}; the run goes on with MIR's code\n",tiny->result.error().text());
    if (mir && mir->started && mir->finished.load(std::memory_order_acquire)) return;
    if (Result<> placed=place(*tiny); !placed) return log(XPP_LOG_WARN,"{}; the run goes on with MIR's code\n",placed.error().text());
    log(XPP_LOG_INFO,"The {} is in use (TinyCC, {})\n",what,wait?"waited for":"compiled on a thread while the run went on");
    if (mir && !mir->started) mir->due_work=s.parser.native_work;
}

/* the programs' code taken from their build (build_native). With a processor to spare the build in the slot may be TinyCC's on a thread
   (W895), its MIR build the next: TinyCC's is taken first, its code placed unless MIR's is ready already (MIR's code is never replaced
   by TinyCC's), its error logged once with its place; MIR's build is then the slot's, taken as before. `on_threads`: a run on threads
   (native_ready) keeps TinyCC's code once it is in use, so MIR's build is dropped, not waited for (W821). */
void take_programs(const SessionParts &s, bool wait, bool on_threads = false)
{
    Model &m=s.model();
    take_tiny(s,m.native_build,wait,"native code",[&](NativeBuild &tiny){
        return place_programs(m,*tiny.result,tiny.rhs_symbol,tiny.derived_symbol,tiny.equations);});
    /* only a write when there is a build to drop: native_ready runs on the job threads too (autox_parallel), and a write of a null
       pointer is still a write to the Model they share with the core thread's reads (tsancheck) */
    if (on_threads && m.native_build && m.native_program && m.native_program->compiler()==native::Compiler::TinyCC) m.native_build.reset();
    const std::shared_ptr<NativeBuild> build=taken(s,m.native_build,wait);
    if (!build) return;
    /* the programs by their names again, not by pointers kept since the translation: a vector of them may have
       grown (a derived parameter added, the browser's column), and a program edited since (dae_fun.cpp's guess)
       is no longer compiled */
    if (!build->result) return compile_failed(s,build->result.error());
    if (auto placed=place_programs(m,*build->result,build->rhs_symbol,build->derived_symbol,build->equations); !placed) return compile_failed(s,placed.error());
    log(XPP_LOG_INFO,"The native code is in use (MIR, {})\n",wait?"waited for":"built while the run went on");
}

/* the exact Jacobian's functions taken from their build (build_native): TinyCC's head and MIR's next as take_programs does. Until
   then, and after a failure of MIR's (logged), the code in use stays, or its derivatives are evaluated from their graph, bit for bit
   the same */
void take_jacobian(const SessionParts &s, bool wait, bool on_threads = false)
{
    ExactJacobian &j=s.model().jacobian;
    take_tiny(s,j.build,wait,"exact Jacobian's native code",[&](NativeBuild &tiny){return place_jacobian(j,*tiny.result);});
    if (on_threads && j.build && j.code && j.code->compiler()==native::Compiler::TinyCC) j.build.reset();
    const std::shared_ptr<NativeBuild> build=taken(s,j.build,wait);
    if (!build) return;
    const auto failed=[&](const Error &error) {
        log(XPP_LOG_WARN,"{}\n",error.text());
        if (j.code) return;
        j.states.function=nullptr;
        j.time.function=nullptr;
        for (auto &[k,column]:j.by_constant) column.function=nullptr;
    };
    if (!build->result) return failed(build->result.error());
    if (auto placed=place_jacobian(j,*build->result); !placed) return failed(placed.error());
    log(XPP_LOG_INFO,"The exact Jacobian's native code is in use (MIR, {})\n",wait?"waited for":"built while the run went on");
}
}

std::shared_ptr<NativeBuild> pending_build(const SessionParts &s, IrModule ir, Place place, bool tier_one, std::uint64_t code_nodes, size_t repeat_nodes)
{
    auto build=std::make_shared<NativeBuild>();
    build->ir=std::move(ir);
    build->place=std::move(place);
    /* the count the interpreter's trigger is due by: the IR nodes, and those the copies of a Repeat would have had (Generator::repeat_nodes) */
    const size_t nodes=build->ir.nodes.size()+repeat_nodes;
    build->due=s.parser.interpreted_ops+(spare_processor()?INTERPRETED_OPS_BEFORE_BUILD:INTERPRETED_OPS_PER_NODE_BEFORE_BUILD*nodes);
    build->due_work=!tier_one?NO_WORK_DUE:s.parser.native_work+(spare_processor()?0:NATIVE_EVALUATIONS_PER_NODE*(code_nodes+MIR_SET_UP_NODES));
    return build;
}

/* TinyCC's compile of the programs or the exact Jacobian on a thread of its own (W895): due at once, so the first right-hand side
   starts it. The module is copied: MIR's build keeps the other. */
std::shared_ptr<NativeBuild> thread_build(const SessionParts &s, const IrModule &ir, Place place)
{
    auto build=std::make_shared<NativeBuild>();
    build->compiler=native::Compiler::TinyCC;
    build->ir=ir;
    build->place=std::move(place);
    build->due=s.parser.interpreted_ops;
    build->due_work=NO_WORK_DUE;
    return build;
}

/* The programs' code placed in the model: each program's function and the right-hand side's, every address found before any is
   set, so code that lacks one changes nothing; the code in use before (TinyCC's, when MIR's comes) is released by the
   assignment, which no call runs across (the core thread, at the start of a right-hand side, or before the threads start) */
Result<> place_programs(Model &m, std::unique_ptr<native::Code> &code, const std::string &rhs_symbol, const std::string &derived_symbol, bool equations)
{
    const auto entries=model_programs(m);
    std::vector<std::pair<Program *,void *>> functions;
    for (const auto &entry:entries) {
        if (!entry.code->compiled) continue;
        auto address=code->function(entry.symbol);
        if (!address) return std::unexpected(address.error());
        functions.emplace_back(entry.code,*address);
    }
    void *rhs=nullptr;
    if (!rhs_symbol.empty()) {
        auto address=code->function(rhs_symbol);
        if (!address) return std::unexpected(address.error());
        rhs=*address;
    }
    void *derived=nullptr;
    if (!derived_symbol.empty()) {
        auto address=code->function(derived_symbol);
        if (!address) return std::unexpected(address.error());
        derived=*address;
    }
    for (const auto &[program,address]:functions) program->native=reinterpret_cast<decltype(Program::native)>(address);
    if (!rhs_symbol.empty()) m.native_rhs=reinterpret_cast<decltype(Model::native_rhs)>(rhs);
    if (!derived_symbol.empty()) m.compiler.native_derived=reinterpret_cast<decltype(CompilerTables::native_derived)>(derived);
    m.native_equations=equations;
    m.native_program=std::move(code);
    return {};
}

/* the exact Jacobian's functions placed (place_programs' rule): each one's address first, then all set */
Result<> place_jacobian(ExactJacobian &j, std::unique_ptr<native::Code> &code)
{
    std::vector<std::pair<JacobianProgram *,void *>> functions;
    const auto address=[&](const std::string &name,JacobianProgram &p) -> Result<> {
        auto found=code->function(name);
        if (!found) return std::unexpected(found.error());
        functions.emplace_back(&p,*found);
        return {};
    };
    for (auto &[k,column]:j.by_constant)
        if (auto r=address(xpp::format("j_c{}",k),column); !r) return r;
    if (auto r=address("j_time",j.time); !r) return r;
    if (auto r=address("j_states",j.states); !r) return r;
    for (const auto &[p,fn]:functions) p->function=reinterpret_cast<decltype(JacobianProgram::function)>(fn);
    j.code=std::move(code);
    return {};
}

void build_native(const SessionParts &s, bool wait)
{
    take_programs(s,wait);
    take_jacobian(s,wait);
}

bool native_ready(const SessionParts &s)
{
    /* a run on threads never has its code swapped while they run: take_programs and take_jacobian wait for TinyCC's code and, with it
       in use, drop MIR's build so the threads run TinyCC's (W821); otherwise MIR's build is waited for, as before (W715) */
    take_programs(s,true,true);
    take_jacobian(s,true,true);
    return s.parser.host->pure_rhs_ready(*s.parser.owner);
}
}
