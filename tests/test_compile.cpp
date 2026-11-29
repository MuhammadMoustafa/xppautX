#include "load_args.h"
#include "xpptest.h"
#include "model_native.h"
#include "expr_program.h"
#include "session.h"
#include "form_ode.h"
#include "expr.h"
#include "model_numerics.h"
#include "xpp_log.h"
#include "my_rhs.h"
#include "model.h"
#include "model_record.h"
#include "model_files.h"
#include "odex.h"
#include "xpp_error.h"
#include "xpp_globals.h"
#include "xpp_math.h"
#include <algorithm>
#include <bit>
#include <cstdint>
#include <limits>
#include <set>
#include <stdio.h>
#include <array>
#include <atomic>
#include <memory>
#include <span>
#include <string>
#include <utility>
#include <vector>

namespace {
std::vector<int> number(double x)
{
    const auto halves=xpp::expr::number_halves(x);
    return {NUMSYM,halves[1],halves[0],ENDEXP};
}

/* depth sums of 0 to 0, one inside the other, of 0: the program, ended by end */
std::vector<int> nested_sums(int depth,int end)
{
    const auto zero=number(0.0);
    const std::vector<int> bound(zero.begin(),zero.end()-1);
    std::vector<int> p=bound;
    p.push_back(end);
    for (int i=0;i<depth;++i) {
        std::vector<int> body=p;
        body.back()=ENDSUM;
        p=bound;
        p.insert(p.end(),bound.begin(),bound.end());
        p.push_back(SUMSYM);
        p.push_back(static_cast<int>(body.size()));
        p.insert(p.end(),body.begin(),body.end());
        p.push_back(end);
    }
    return p;
}
}

std::uint64_t bits(double x) { return std::bit_cast<std::uint64_t>(x); }
template <class A> bool same(const A &a,const A &b)
{
    for (size_t i=0;i<a.size();++i) if (bits(a[i])!=bits(b[i])) return false;
    return true;
}

/* Program i compiled and interpreted, each from the same state: the same value, and
   the same left behind (the variables SET writes, the sum's I', the generator's next
   draws). */
void same_both_ways(xpp::Session &s,const xpp::Program &code)
{
    const auto variables=s.parser.variables;
    const auto constants=s.parser.constants;
    s.random.seed(7);
    const std::string random=s.random.save();
    const double native=xpp::evaluate(s.parser,code);
    const auto native_variables=s.parser.variables;
    const auto native_constants=s.parser.constants;
    const std::string native_random=s.random.save();
    s.parser.variables=variables;
    s.parser.constants=constants;
    CHECK(s.random.load(random));
    /* interpreted: the same program without its native function */
    xpp::Program interpreted_code=code;
    interpreted_code.native=nullptr;
    const double interpreted=xpp::evaluate(s.parser,interpreted_code);
    CHECK(bits(native)==bits(interpreted));
    CHECK(same(native_variables,s.parser.variables));
    CHECK(same(native_constants,s.parser.constants));
    CHECK(native_random==s.random.save());
    s.parser.variables=variables;
    s.parser.constants=constants;
}

/* The right-hand side by the model's one native function (W468, W469) and
   interpreted program by program, each from the same state: the fixed
   variables alone (fix_only) and, when the function writes the equations,
   the whole right-hand side (my_rhs), the same left behind (the
   variables, what SET writes, the generator's next draws) and the same
   derivatives; and, when the model's right-hand side is autoX's pure one,
   the same by its path on copies of the arrays. */
void same_rhs(xpp::Session &s)
{
    const xpp::Model &m=s.model();
    CHECK(m.native_rhs!=nullptr);
    const size_t node=static_cast<size_t>(m.node);
    const auto variables=s.parser.variables;
    const auto constants=s.parser.constants;
    std::vector<double> y(node),native_ydot(node),ydot(node);
    for (size_t i=0;i<node;++i) y[i]=variables[i+1];
    for (const bool whole:{false,true}) {
        if (whole && !m.native_equations) break;
        /* run, natively then interpreted, from the same state */
        auto run=[&](std::vector<double> &out) {
            s.parser.variables=variables;
            s.parser.constants=constants;
            s.random.seed(7);
            if (whole) my_rhs(s,variables[0],y.data(),out.data(),m.node);
            else fix_only(s);
        };
        run(native_ydot);
        const auto native_variables=s.parser.variables;
        const auto native_constants=s.parser.constants;
        const std::string native_random=s.random.save();
        s.numerics->compile=false;
        CHECK(compile_model(s).has_value());
        run(ydot);
        s.numerics->compile=true;
        CHECK(compile_model(s).has_value());
        CHECK(same(native_variables,s.parser.variables));
        CHECK(same(native_constants,s.parser.constants));
        CHECK(native_random==s.random.save());
        if (whole) CHECK(same(native_ydot,ydot));
    }
    if (m.rhs_impurity.empty()) {
        auto c=constants;
        auto v=variables;
        pure_rhs(s,0.0,y.data(),ydot.data(),c.data(),v.data(),s.parser.native_work);
        s.parser.variables=variables;
        fix_only(s);
        for (size_t i=node+1;i<=node+static_cast<size_t>(m.fix_var);++i) CHECK(bits(s.parser.variables[i])==bits(v[i]));
        if (m.native_equations) {
            /* the integrators' order: my_rhs from the same state */
            s.parser.variables=variables;
            my_rhs(s,variables[0],y.data(),native_ydot.data(),m.node);
            CHECK(same(native_ydot,ydot));
        }
    }
    s.parser.variables=variables;
    s.parser.constants=constants;
}

TEST_CASE("test_compile")
{
    auto model=std::make_unique<xpp::Model>();
    auto session=std::make_unique<xpp::Session>(*model);
    auto &s=*session;
    auto &m=*model;
    xpp::init_rpn(s.parser);
    CHECK(xpp::add_var(s.parser,"t",0.0)==0);
    CHECK(xpp::add_var(s.parser,"x",2.0)==0);
    for (const auto *name:{"z0","z1","z2","z3"}) CHECK(xpp::add_var(s.parser,name,0.0)==0);
    CHECK(xpp::add_con(s.parser,"par",3.0)==0);
    m.this_file="compile.odex";
    m.record->files.push_back({m.this_file,"\n\n\n\n\n\nx' = sum(0,0)of(0)\n"});
    m.record->statement_files={m.this_file};
    xpp::odex::Statement statement;
    statement.kind=xpp::odex::Statement::Kind::Ode;
    statement.name="x";
    statement.pos.line=7;
    m.record->statements.push_back(statement);
    xpp::index_model_places(m);
    m.node=1;
    xpp::size_variables(s, 1024); /* the programs below, one each */
    m.uvar_names[0]="x";
    int count=0;
    auto append=[&](std::vector<int> p) { m.programs[count++].rpn=std::move(p); };
    auto expression=[&](const std::string &text) {
        std::vector<int> p;
        int length=0;
        CHECK(xpp::add_expr(s.parser,text,p,&length)==0);
        append(std::move(p));
    };
    for (double x:{0.1,1e-300,std::numeric_limits<double>::denorm_min(),-0.0}) append(number(x));
    for (const auto *text:{"par+x", "par-x", "par*x", "par/x", "1/0", "0/0",
         "if(x)then(if(par)then(0.1)else(1e-300))else(-0.0)",
         "2*if(x)then(3)else(4)+1", "if(x)then(3)else(if(par)then(4)else(5))"}) expression(text);
    m.compiler.ieee_division=true;
    expression("1/0"); expression("0/0"); expression("1/(-0.0)");
    /* the back ends write NEGATE_FUNCTION as a sign flip: it must be the table's neg */
    CHECK(xpp::expr::fun1[xpp::expr::NEGATE_FUNCTION](2.5)==-2.5);
    CHECK(std::signbit(xpp::expr::fun1[xpp::expr::NEGATE_FUNCTION](0.0)));
    /* Every pure built-in table entry, including noncommutative functions. */
    for (size_t i=0;i<xpp::expr::fun1.size();++i) {
        if (!xpp::expr::fun1[i]) continue;
        append({COM(CONTYPE,0),COM(FUN1TYPE,static_cast<int>(i)),ENDEXP});
    }
    for (size_t i=0;i<xpp::expr::fun2.size();++i) {
        if (!xpp::expr::fun2[i]) continue;
        append({COM(VARTYPE,1),COM(CONTYPE,0),COM(FUN2TYPE,static_cast<int>(i)),ENDEXP});
    }
    CHECK(xpp::add_ufun_name(s.parser,"f",0,2)==0);
    CHECK(xpp::add_ufun_name(s.parser,"g",1,2)==0);
    /* r draws and q sums: callers must call them in order, as statements */
    CHECK(xpp::add_ufun_name(s.parser,"r",2,2)==0);
    CHECK(xpp::add_ufun_name(s.parser,"q",3,1)==0);
    m.compiler.nfun=4;
    const std::array<std::string,2> args{"A","B"};
    CHECK(xpp::add_ufun_new(s.parser,0,"a-b",args)==0);
    CHECK(xpp::add_ufun_new(s.parser,1,"f(a,f(b,1))*2",args)==0);
    CHECK(xpp::add_ufun_new(s.parser,2,"a+ran(b)",args)==0);
    CHECK(xpp::add_ufun_new(s.parser,3,"sum(0,2)of(a*i')",{args.data(),1})==0);
    expression("g(x,par)+f(par,x)");
    /* sums (nested ones share I'), shifts, set, the index, random draws and delays:
       state-changing operations keep the interpreter's order, even in a branch,
       a function's call or a sum's body */
    for (const auto *text:{"sum(0,3)of(i'*par)", "sum(1,2)of(sum(1,3)of(i'+x))+i'", "sum(3,1)of(1)",
         "sum(0,2)of(shift(z0,i'))", "x+sum(0,1)of(set(z0,1,x*2))+z1",
         "shift(z0,1)+ishift(z0,1)+shift(par,1)", "z1+set(z0,1,7)+z1", "set(z0,1,z1+1)*set(z0,2,z1)",
         "if(x)then(set(z0,2,3)+ran(1))else(z2)+z2", "z2+if(par)then(set(z0,2,x+1))else(z1)",
         "if(x)then(sum(0,2)of(z1+i'))else(z1)*i'", "if(par)then(if(x)then(set(z0,1,1))else(ran(1)))else(z1)+z1",
         "ran(1)-ran(1)", "normal(par,2)*poisson(3)", "normal(ran(1),ran(2))", "ran(par)+if(x)then(ran(2))else(normal(1,2))",
         "@+x", "delay(z0,2)+delay(x,1)", "del_shft(z0,1,2)-x", "q(x)+r(x,par)-r(par,x)", "x*q(par)+z0*r(x,x)+r(1,z1)",
         "r(ran(1),ran(2))", "r(set(z0,1,1),z1)"}) expression(text);
    /* a squared value is a product (W466): every kind of operand, and the values where a
       product and a correctly rounded pow could differ */
    const int first_square=count;
    for (const auto *text:{"x^2", "x**2", "par^2", "(x*par+1)^2", "tanh(x)^2", "(x^2)^2", "x^2+x^2", "2^x", "x^3", "x^(1+1)",
         "x^par", "1/x^2", "if(x)then((x+1)^2)else(par^2)", "if(x)then(x)else(1)^2", "sum(0,2)of((i'+x)^2)", "set(z0,1,x)^2+z1^2+x^2",
         "ran(1)^2", "g(x,par)^2", "q(x)^2",
         /* a repeated math call is made once (W467), except across what changes its argument or what may not run */
         "tanh(x)+tanh(x)", "tanh(x)*tanh(x)-atan2(x,par)/atan2(x,par)", "sin(x*par)^2+cos(x*par)^2+sin(x*par)",
         "tanh(z1)+set(z0,1,x*2)+tanh(z1)", "z1+tanh(z1)+set(z0,1,par)*0+tanh(z1)", "ran(1)+tanh(x)+ran(1)+tanh(x)",
         "tanh(x)+if(par)then(tanh(x)+sin(x))else(sin(x)*2)+sin(x)", "if(x)then(sin(x)+sin(x))else(sin(x))+sin(x)",
         "tanh(x)+sum(0,2)of(tanh(x)+tanh(i')+tanh(i'))+tanh(x)", "sum(0,2)of(tanh(i'))+sum(0,2)of(tanh(i'))",
         "sum(0,2)of(tanh(set(z0,1,i')*1+i'))+tanh(z1)", "tanh(q(x))+tanh(q(x))", "tanh(g(x,par))*tanh(g(x,par))+g(x,par)",
         "atan2(x,par)+atan2(par,x)+x^par*x^par", "(1/x)^2+(1/x)^2+exp(1/x)+exp(1/x)",
         /* a literal whole exponent up to 16 is multiplied out (W471), compiled and interpreted alike */
         "x^4", "x^5", "x^6", "x^7", "x^8", "x^9", "x^10", "x^11", "x^12", "x^13", "x^14", "x^15", "x^16", "x**3",
         "(x*par+1)^7", "tanh(x)^5+tanh(x)^3", "if(x)then((x+1)^3)else(par^4)", "sum(0,2)of((i'+x)^5)", "x^3^2",
         "x^17", "x^(-3)", "x^2.5", "x^1", "x^0", "x^16.0"}) expression(text);
    const int after_square=count;
    /* which power the compiler writes: INTEGER_POWER for a literal whole 2 to 16 only */
    auto writes=[&](const std::string &text,int index) {
        std::vector<int> p;
        int length=0;
        CHECK(xpp::add_expr(s.parser,text,p,&length)==0);
        return std::ranges::find(p,COM(FUN2TYPE,index))!=p.end();
    };
    for (int n=2;n<=16;++n) CHECK(writes("x^"+std::to_string(n),xpp::expr::INTEGER_POWER));
    CHECK(writes("x**3",xpp::expr::INTEGER_POWER) && writes("(x+1)^16.0",xpp::expr::INTEGER_POWER));
    for (const auto *text:{"x^17","x^2.5","x^par","x^(-3)","x^0","x^1","x^(1+2)","x^(3*1)"})
        CHECK(writes(text,xpp::expr::POW) && !writes(text,xpp::expr::INTEGER_POWER));
    const int first_outside=count;
    expression("shift(t,-1)");
    expression("shift(t,"+std::to_string(s.parser.variables.size())+")");
    expression("shift(t,"+std::to_string(s.parser.variables.size()+1)+")");
    auto compiled=compile_model(s);
    if (!compiled) printf("%s\n",compiled.error().text().c_str());
    CHECK(compiled.has_value());
    CHECK(m.native_program!=nullptr);
    for (double x:{-0.0,0.0,1.0,-2.5}) {
        for (size_t i=0;i<s.parser.variables.size();++i) s.parser.variables[i]=0.5*static_cast<double>(i%7)-1.0;
        s.parser.variables[1]=x;
        s.parser.constants[2]=x+4.0;
        for (int i=0;i<count;++i) same_both_ways(s,m.programs[i]);
    }
    for (const double x:{-0.0,0.0,1.0,-1.0,1.5,-2.5,1e154,-1e155,1e200,-1e308,1e-160,-1e-162,1e-170,
         std::numeric_limits<double>::denorm_min(),-std::numeric_limits<double>::denorm_min(),std::numeric_limits<double>::min(),
         std::numeric_limits<double>::max(),std::numeric_limits<double>::infinity(),-std::numeric_limits<double>::infinity(),
         std::bit_cast<double>(std::uint64_t{0x7ff8000000001234}),std::bit_cast<double>(std::uint64_t{0xfff8000000005678}),
         std::bit_cast<double>(std::uint64_t{0x7ff0000000000001}),std::bit_cast<double>(std::uint64_t{0xfff0000000000bad})}) {
        for (size_t i=0;i<s.parser.variables.size();++i) s.parser.variables[i]=0.5*static_cast<double>(i%7)-1.0;
        s.parser.variables[1]=x;
        s.parser.constants[2]=x;
        for (int i=first_square;i<after_square;++i) same_both_ways(s,m.programs[i]);
    }
    for (int i=first_outside;i<first_outside+3;++i) {
        CHECK(xpp::evaluate(s.parser,m.programs[i])==0.0);
        CHECK(xpp::evaluate(s.parser,m.programs[i].rpn)==0.0);
    }
    /* Refusal is local, keeps a source warning, and propagates to callers. */
    m.programs[0].rpn=nested_sums(16,ENDEXP);
    CHECK(compile_model(s).has_value());
    m.programs[0].rpn=nested_sums(17,ENDEXP);
    {
        xpp::LogCapture messages;
        const auto refused=compile_model(s);
        CHECK(refused.has_value());
        CHECK(refused && refused->size()==1);
        if (refused && !refused->empty()) {
            CHECK(refused->front().place.file==m.this_file);
            CHECK(refused->front().place.line==7);
            CHECK(!refused->front().place.source.empty());
            xpp::log(XPP_LOG_WARN,"{}\n",refused->front().text());
        }
        CHECK(m.native_program!=nullptr);
        CHECK(m.programs[0].native==nullptr);
        CHECK(m.programs[1].native!=nullptr);
        CHECK(messages.text().find("compile.odex:7: not compiled: sums nested too deep; running the interpreter")!=std::string::npos);
    }
    CHECK(xpp::evaluate(s.parser,m.programs[0])==0.0);
    for (const auto &invalid:std::vector<std::vector<int>>{{COM(CONTYPE,static_cast<int>(s.parser.constants.size())),ENDEXP},
         {COM(VARTYPE,static_cast<int>(s.parser.variables.size())),ENDEXP},{COM(FUN1TYPE,26),ENDEXP},{MYIF,999999,ENDEXP},{NUMSYM,0}}) {
        m.programs[0].rpn=invalid;
        CHECK(compile_model(s).has_value());
        CHECK(m.programs[0].native==nullptr);
        CHECK(m.programs[1].native!=nullptr);
    }
    const auto function=m.compiler.ufun_programs[0].rpn;
    m.compiler.ufun_programs[0].rpn={COM(USTACKTYPE,0),COM(USTACKTYPE,1),COM(UFUNTYPE,0),2,ENDFUN,2,ENDEXP};
    CHECK(compile_model(s).has_value());
    CHECK(m.compiler.ufun_programs[0].native==nullptr);
    CHECK(m.compiler.ufun_programs[1].native==nullptr); /* g calls f */
    CHECK(m.compiler.ufun_programs[2].native!=nullptr);
    m.compiler.ufun_programs[0].rpn=function;
    /* W821: translate_model installs TinyCC's code at once (the run starts on it), and MIR's build is pending: due after as many
       calls of TinyCC's code as its compile is worth (no processor to spare here); the core thread takes MIR's code once the
       thread is done (my_rhs), and a run on threads keeps the code it has (native_ready) */
    /* one processor (the build waits for the run's calls, not for a spare CPU), whatever the machine: the test's own counts decide */
    const auto measured_threads=program.measure_physical_threads;
    program.measure_physical_threads=[] { return 1u; };
    CHECK(xpp::translate_model(s).has_value());
    CHECK(m.native_build && !m.native_build->started && m.native_program && m.native_program->compiler()==xpp::native::Compiler::TinyCC);
    CHECK(m.programs[1].compiled && m.programs[1].native!=nullptr);
    CHECK(!pure_rhs_ready(s));
    xpp::build_native(s,false); /* not due: nothing starts */
    CHECK(m.native_build && !m.native_build->started);
    CHECK(!m.native_build->needs_attention(s.parser.interpreted_ops,s.parser.native_work) && m.native_build->due_work>s.parser.native_work);
    CHECK(m.native_build->needs_attention(s.parser.interpreted_ops,m.native_build->due_work));
    s.parser.native_work=m.native_build->due_work;
    /* due, with no processor to spare: the thread starts and the run waits for its code at once (W817), taken here */
    xpp::build_native(s,false);
    CHECK(!m.native_build && m.native_program && m.native_program->compiler()==xpp::native::Compiler::MIR && m.programs[1].native!=nullptr);
    CHECK(xpp::translate_model(s).has_value() && m.native_build && m.native_program->compiler()==xpp::native::Compiler::TinyCC);
    CHECK(xpp::native_ready(s)==m.rhs_impurity.empty() && !m.native_build && m.native_program);
    program.measure_physical_threads=measured_threads;
    /* W895: with a processor to spare TinyCC compiles the programs on a thread of its own, and the run starts on the interpreter: the
       first evaluations are interpreted (the programs' native pointers are unset until the thread's code is taken), and the later ones
       native, bit for bit the same. Two processors beyond the core's (three in all) make MIR's build due at once as well; one makes it
       due once TinyCC's code is in use. */
    using Count=unsigned (*)();
    for (const Count count : {Count{[] { return 2u; }}, Count{[] { return 3u; }}}) {
        program.measure_physical_threads=count;
        CHECK(xpp::translate_model(s).has_value());
        CHECK(!m.native_program && m.native_build && m.native_build->compiler==xpp::native::Compiler::TinyCC && !m.native_build->started);
        CHECK(m.native_build->next && m.native_build->next->compiler==xpp::native::Compiler::MIR && !m.native_build->next->started);
        CHECK(m.programs[1].compiled && m.programs[1].native==nullptr);
        const double interpreted=xpp::evaluate(s.parser,m.programs[1]);
        xpp::build_native(s,false); /* due: the thread starts, and TinyCC's code is taken once it has finished */
        CHECK(!m.native_build || m.native_build->started || m.native_build->compiler==xpp::native::Compiler::MIR);
        CHECK(xpp::native_ready(s)==m.rhs_impurity.empty() && !m.native_build);
        /* with one processor to spare MIR's build waits for TinyCC's code; with two it runs beside it and may finish first (macOS's runners),
           and its code is never replaced by TinyCC's */
        CHECK(m.native_program && (count()==3u || m.native_program->compiler()==xpp::native::Compiler::TinyCC) && m.programs[1].native!=nullptr);
        CHECK(xpp::evaluate(s.parser,m.programs[1])==interpreted);
    }
        s.numerics->compile=false;
    m.programs[0].rpn=number(0.1);
    CHECK(compile_model(s).has_value());
    CHECK(!m.native_program);
    CHECK(xpp::evaluate(s.parser,m.programs[0])==0.1);
    s.numerics->compile=true;
    CHECK(compile_model(s).has_value());
    /* z0 to z3 as fixed variables and x' after them, compiled as one function (W468,
       W469): a math call is made once across them, except across what changes its argument (a fixed variable
       written, read by name, by a user function or by a shift; a set; a draw) or what may
       not run (a branch, a sum). w reads z1; f only its arguments. */
    CHECK(xpp::add_ufun_name(s.parser,"w",4,1)==0);
    m.compiler.nfun=5;
    CHECK(xpp::add_ufun_new(s.parser,4,"z1*a",{args.data(),1})==0);
    m.fix_var=4;
    for (const auto &fixed:std::vector<std::array<const char *,5>>{
         {"tanh(x*par)+tanh(z3)*tanh(z0)", "tanh(x*par)", "tanh(x*par)^2+z0", "tanh(z0)+tanh(x*par)", "tanh(z0)*tanh(z1)+tanh(x*par)"},
         {"tanh(z1)+tanh(z2)+tanh(x)", "tanh(z1)+tanh(z2)", "tanh(x)", "tanh(z1)+tanh(z2)", "tanh(z1)*tanh(z3)+tanh(z2)"},
         {"tanh(z3)+tanh(z0)", "z3+tanh(z3)", "tanh(z3)*2", "tanh(z0)", "tanh(z3)+tanh(z0)"},
         {"tanh(x)+set(z0,1,par)*0+tanh(z2)+tanh(x)", "tanh(z2)", "set(z0,2,par)*0+tanh(z2)", "tanh(z2)+tanh(x)", "tanh(x)+tanh(z2)"},
         {"tanh(w(x))+tanh(f(x,par))", "tanh(w(x))", "tanh(x)", "tanh(w(x))+tanh(f(x,par))", "tanh(f(x,par))+tanh(w(x))"},
         {"tanh(shift(z0,1))+tanh(par)", "tanh(shift(z0,1))", "tanh(par)", "tanh(shift(z0,1))", "z1+tanh(shift(z0,1))"},
         {"tanh(x)+if(x)then(tanh(x))else(tanh(par))", "if(x)then(tanh(x))else(0)", "tanh(x)+sum(0,2)of(tanh(x))", "if(par)then(tanh(x))else(tanh(par))+tanh(x)", "sum(0,1)of(tanh(i'))+tanh(x)"},
         {"ran(1)+tanh(x)+normal(0,1)", "ran(1)+tanh(x)", "tanh(x)+ran(1)", "normal(0,1)*tanh(x)", "tanh(x)"}}) {
        count=0;
        for (const char *text:fixed) expression(text);
        CHECK(compile_model(s).has_value());
        for (const double x:{-0.0,1.0,-2.5,1e200,std::numeric_limits<double>::infinity(),std::bit_cast<double>(std::uint64_t{0x7ff8000000001234})}) {
            for (size_t i=0;i<s.parser.variables.size();++i) s.parser.variables[i]=0.5*static_cast<double>(i%7)-1.0;
            s.parser.variables[1]=x;
            s.parser.constants[2]=x+4.0;
            same_rhs(s);
            CHECK(m.native_equations);
        }
    }
    /* Models with lookup tables, networks, vectorizers, kernels, delays, sums and shifts,
       Markov chains, integral equations and draws: every equation of each, as loaded, from
       its own state and a changed one, and the loaded model compiled whole. */
    std::set<std::string> kinds;
    int whole=0; /* the models whose whole right-hand side is native */
    for (const auto *path:{"tools/models/compile_derived.odex", "tools/models/compile_inline.odex", "examples/canonical/swindale.odex", "examples/canonical/gb_wnet.odex", "examples/ode/koho.odex",
         "examples/ode/angela.odex", "examples/ode/gausvolt.odex", "examples/ode/kuramot100.odex",
         "examples/ode/waterwheel.odex", "examples/canonical/mackey.odex", "examples/ode/kohox.odex",
         "examples/ode/dae.odex", "examples/canonical/huygens.odex", "examples/canonical/qif-noise.odex",
         "examples/ode/amari2.odex", "examples/ode/wave.odex", "examples/ode/chemotax.odex", "examples/ode/lecdiff200.odex", "examples/ode/kepler.odex", "examples/ode/lamvolt.odex", "examples/ode/junk2.odex", "examples/ode/mu26.odex"}) {
        std::string file=path;
        char name[]="test_compile";
        char *argv[]={name,file.data(),nullptr};
        auto loaded=load_args(2,argv,1);
        CHECK(loaded.has_value());
        if (!loaded) continue;
        xpp::build_native(**loaded,true); /* the load translates; every program's code is checked here */
        xpp::Session &t=xpp::client_session();
        CHECK(t.model().native_program!=nullptr);
        /* a right-hand side's work counts the sums of the equations it calls (W821): kuramot100's 100 sums of 100 terms */
        if (file.ends_with("kuramot100.odex")) CHECK(t.model().native_rhs_nodes>10000);
        for (int round=0;round<2;++round) {
            for (size_t i=0;i<t.parser.variables.size();++i) t.parser.variables[i]+=0.01*static_cast<double>(round*(i%5));
            for (const auto &entry:xpp::model_programs(t.model())) {
                kinds.insert(entry.symbol.substr(0,entry.symbol.find_first_of("0123456789")));
                CHECK(entry.code->native!=nullptr || entry.code->in_rhs);
                /* an equation only p_rhs compiles (W708) is checked by same_rhs below */
                if (entry.code->in_rhs) continue;
                if (entry.user_index<0) same_both_ways(t,*entry.code);
                else {
                    /* A raw caller exercises the native function's argument-stack
                       bridge, then the interpreter exercises the same call. */
                    xpp::Program caller;
                    for (int a=0;a<t.model().compiler.narg_fun[entry.user_index];++a) {
                        const auto arg=number(0.25+static_cast<double>(a));
                        caller.rpn.insert(caller.rpn.end(),arg.begin(),arg.end()-1);
                    }
                    caller.rpn.insert(caller.rpn.end(),{COM(UFUNTYPE,entry.user_index),t.model().compiler.narg_fun[entry.user_index],ENDEXP});
                    same_both_ways(t,caller);
                }
                if (entry.dynamic_operands) {
                    const auto operands=entry.code->rpn;
                    /* Changing a network operand must change its native read too. */
                    entry.code->rpn[0]=COM(VARTYPE,0);
                    entry.code->rpn[1]=COM(VARTYPE,1);
                    same_both_ways(t,*entry.code);
                    entry.code->rpn=operands;
                }
            }
            if (t.model().native_rhs) same_rhs(t);
            /* every program of these models compiles: the whole right-hand side does when nothing runs inside it */
            CHECK(t.model().native_equations==(t.model().nnetwork==0 && t.model().nsvar==0 && t.model().naeqn==0));
            whole+=t.model().native_equations;
        }
    }
    CHECK(whole>0);
    for (const auto *kind:{"p_eq","p_fun","p_solv","p_dae","p_markov","p_kernel","p_convolution","p_condition","p_event","p_derived","p_network"})
        CHECK(kinds.contains(kind));
    TEST_REPORT("compiled programs");
}
