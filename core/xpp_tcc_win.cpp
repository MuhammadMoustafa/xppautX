/* The TinyCC driver's platform primitive (xpp_tcc_internal.h) for Windows (x86_64, the only Windows build). A function whose frame
   is 4096 bytes or more calls __chkstk in its prologue (x86_64-gen.c gen_func_epilog), which probes the frame a page at a time so
   the stack's guard page is met in order, then makes the frame itself. TinyCC's own routine is its runtime library's
   (third_party/tinycc/win32/lib/chkstk.S, LGPL-2.1, as TinyCC), which a compile with -nostdlib does not link: without it every
   model with such a function (mu26, motoneuron6c) was refused, "unresolved reference to '__chkstk'" (W924). Its x86_64 part,
   given to TinyCC's assembler as top-level asm; the loop's label renamed so no name of the module's can meet it. */
#include "xpp_tcc_internal.h"

namespace xpp::tcc {

const char *runtime_text()
{
    return "__asm__(\n"
           "\".globl __chkstk\\n\"\n"
           "\"__chkstk:\\n\"\n"
           "\"    xchg (%rsp),%rbp\\n\"\n"     /* store rbp, get the return address */
           "\"    push %rbp\\n\"\n"            /* push the return address */
           "\"    lea 8(%rsp),%rbp\\n\"\n"     /* the frame pointer */
           "\"    push %rcx\\n\"\n"            /* save rcx */
           "\"    mov %rbp,%rcx\\n\"\n"
           "\"    movslq %eax,%rax\\n\"\n"
           "\"xpp_chkstk_page:\\n\"\n"
           "\"    sub $4096,%rcx\\n\"\n"
           "\"    test %rax,(%rcx)\\n\"\n"
           "\"    sub $4096,%rax\\n\"\n"
           "\"    cmp $4096,%rax\\n\"\n"
           "\"    jge xpp_chkstk_page\\n\"\n"
           "\"    sub %rax,%rcx\\n\"\n"
           "\"    test %rax,(%rcx)\\n\"\n"
           "\"    mov %rsp,%rax\\n\"\n"
           "\"    mov %rcx,%rsp\\n\"\n"
           "\"    mov (%rax),%rcx\\n\"\n"      /* restore rcx */
           "\"    jmp *8(%rax)\\n\"\n"
           ");\n";
}

} // namespace xpp::tcc
