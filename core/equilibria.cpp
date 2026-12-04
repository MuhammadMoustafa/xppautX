#include "xpp_path.h"
#include "solver.h"
#include "xpp_ui.h"
#include "analysis_parts.h"
#include "expr.h"
#include "model_options.h"
#include "storage.h"
#include "browse.h"
#include "xpp_log.h"
#include "xpp_math.h"
#include "equilibria.h"
#include "plot_state.h"
#include "jacobian.h"
#include "integrate.h"
#include "runs.h"
#include "xpp_job.h"
#include "model_place.h"
#include "model_options.h"
#include "model_numerics.h"

#include <stdlib.h>
#include <math.h>
#include <stdio.h>
#include <algorithm>
#include <span>
#include <string>
#include <vector>
#include <expected>
#include <optional>
#include "xpp_globals.h"
#include "model.h"
#include "colormap.h"

namespace xpp {
#define DING ping()

namespace {

/* What the equilibrium search finds from a start: the point (in x), the
   Jacobian there and its transposed copy, the eigenvalues and how many of
   them are real or complex, positive or negative. do_sing and
   do_sing_info both begin with it and differ only in what they report. */
struct Equilibrium {
  std::vector<double> buf, old_x;
  std::vector<int> ipivot;
  double *work=nullptr, *oldwork=nullptr, *eval=nullptr, *b=nullptr, *bp=nullptr;
  int rp=0, rn=0, cp=0, cn=0, im=0; /* real/complex, positive/negative; im: imaginary */
  int pose=0, nege=0;               /* the last real positive, negative eigenvalue */
  double bigpos=-1e10, bigneg=1e10; /* the largest of each sign */
  int bpos=0, bneg=0;               /* its index, -1 when it is complex */
  NewtonRun run;                    /* how Newton's method ended */
};

enum class SingStatus { found, no_root, no_eigenvalues };

/* Newton from x for the root, then the eigenvalues of the Jacobian there;
   the counts only when found (q.run says why there is no root, *ierr that
   there is none; x is put back when there is no root). With ghost, a start
   that has no root goes on with its own Jacobian (W518: the ghost of a fold
   has its near-zero eigenvalue), q.run still saying there was no root.
   Leaves work as the Jacobian transposed for the eigenvalue
   solver and oldwork as the Jacobian itself, work then back to oldwork
   transposed (as get_evec wants it). */
xpp::Result<SingStatus> find_equilibrium(EquilibriumModel &model, Equilibrium &q, double *x, double eps, double err, double big, int maxit, int n, int *ierr, bool ghost=false)
{
 int i,j;
 double temp;
 const int kmem=n*(2*n+5)+50;
 q.buf.assign(kmem,0.0);
 q.old_x.assign(x,x+n);
 q.ipivot.assign(n,0);
 q.work=q.buf.data();
 q.oldwork=q.work+n*n;
 q.eval=q.oldwork+n*n;
 q.b=q.eval+2*n;
 q.bp=q.b+n;
 double *ework=q.bp+n;
 if(auto r=newton_iterate(model,x,err,eps,big,q.work,q.run,maxit,n);!r)return std::unexpected(r.error());
 *ierr=q.run.end==NewtonEnd::converged?0:1;
 if(*ierr!=0)
 {
  std::copy(q.old_x.begin(),q.old_x.end(),x);
  if(!ghost)return SingStatus::no_root;
  numerical_jacobian(model,x,q.oldwork,eps,q.work,n,true); /* oldwork is free until the copy below: numerical_jacobian's scratch */
 }
 std::copy(q.work,q.work+n*n,q.oldwork);
/* Transpose for Eigen        */
 for(i=0;i<n;i++)
  for(j=i+1;j<n;j++)
  {
   temp=q.work[i+j*n];
   q.work[i+j*n]=q.work[i*n+j];
   q.work[i*n+j]=temp;
  }
 xpp::real_eigenvalues(n,q.work,q.eval,ework,ierr);
 if(*ierr!=0)return SingStatus::no_eigenvalues;
 for(i=0;i<n;i++)
 {
  double real=q.eval[2*i];
  double imag=q.eval[2*i+1];
  if(model.discrete())real=real*real+imag*imag-1.00;
  if(fabs(imag)<.00000001)imag=0.0;
  if(real<0.0)
  {
    if(imag!=0.0){
      q.cn++;
      if(real<q.bigneg){q.bigneg=real;q.bneg=-1;}
    }
    else
    {
     q.rn++;
     q.nege=i;
     if(real<q.bigneg){q.bigneg=real;q.bneg=i;}
    }
  }
  if(real>0.0)
  {
    if(imag!=0.0){
      q.cp++;
      if(real>q.bigpos){q.bigpos=real;q.bpos=-1;}
    }
    else
    {
     q.rp++;
     q.pose=i;
     if(real>q.bigpos){q.bigpos=real;q.bpos=i;}
    }
  }
  if((real==0.0)&&(imag!=0.0))q.im++;
 }     /* eigenvalue count */
 /* Lets change Work back to transposed oldwork */
 for(i=0;i<n;i++)
  for(j=i+1;j<n;j++)
  {
   temp=q.oldwork[i+j*n];
   q.work[i+j*n]=q.oldwork[i*n+j];
   q.work[i*n+j]=temp;
  }
 return SingStatus::found;
}

/* the same on the Session's own evaluation */
xpp::Result<SingStatus> find_equilibrium(xpp::AnalysisParts &s, Equilibrium &q, double *x, double eps, double err, double big, int maxit, int n, int *ierr, bool ghost=false)
{
 const auto model=session_equilibrium_model(s,n);
 return find_equilibrium(*model,q,x,eps,err,big,maxit,n,ierr,ghost);
}

/* the equilibrium's symbol: saddle, unstable or stable */
int equilibrium_symbol(const Equilibrium &q)
{
 if(((q.rp+q.cp)!=0)&&((q.rn+q.cn)!=0))return 1;
 return (q.rp+q.cp)!=0?0:3;
}

}

void mark_equilibrium(AnalysisParts &s, std::span<const double> x, int symbol)
{
 const GRAPH &g=*s.plot_windows->current;
 const int pop=s.plot_windows->active;
 if(g.TimeFlag||g.ThreeDFlag)return;
 if(pop<0||pop>=static_cast<int>(s.plot_windows->graph.size()))return;
 const int ix=g.xv[0]-1,iy=g.yv[0]-1;
 if(ix<0||iy<0||ix>=static_cast<int>(x.size())||iy>=static_cast<int>(x.size()))return;
 s.marks_shown->windows[static_cast<std::size_t>(pop)].mark_equilibrium({x[static_cast<std::size_t>(ix)],x[static_cast<std::size_t>(iy)],symbol});
}

NewtonCause newton_cause(const AnalysisParts &s, const NewtonRun &run, std::size_t variables)
{
 switch(run.end){
 case NewtonEnd::singular_jacobian:
   return {xpp::format("met a singular Jacobian after {} iterations",run.iterations),""};
 case NewtonEnd::left_box:
   return {xpp::format("went out of the search box after {} iterations (a step of {} per variable is above {})",
                       run.iterations,xpp::number(run.change/static_cast<double>(variables)),named_settings(s.session_parts,{"equilibria.newton.search_limit"})),
           "equilibria.newton.search_limit"};
 case NewtonEnd::max_iterates:
   return {xpp::format("exceeded {} with the last change {} not below {}",named_settings(s.session_parts,{"equilibria.newton.max_iterations"}),
                       xpp::number(run.change),named_settings(s.session_parts,{"equilibria.newton.tolerance"})),
           "equilibria.newton.max_iterations"};
 case NewtonEnd::cancelled:
   return {xpp::format("was stopped after {} iterations",run.iterations),""};
 case NewtonEnd::converged:
 case NewtonEnd::step_error:
   break;
 }
 return {};
}

Error newton_error(const AnalysisParts &s, const NewtonRun &run, std::span<const double> start)
{
 const Model &m=s.model();
 std::string from;
 for(std::size_t i=0;i<start.size();i++)
   from+=xpp::format("{}{} = {}",i?", ":"",m.uvar_names[i],xpp::number(start[i]));
 const NewtonCause cause=newton_cause(s,run,start.size());
 Place place=cause.setting.empty()?Place{}:model_place(m,cause.setting);
 if(place.line==0&&run.end!=NewtonEnd::cancelled)place=model_place(m,m.uvar_names[run.worst]);
 if(place.line==0)place=command_place();
 return {"equilibrium",xpp::format("No equilibrium from {}: Newton's method {}",from,cause.why),place};
}

void record_equilibrium(xpp::AnalysisParts &s, int cp, int cm, int rp, int rm, int im, double *y, double *ev, int n)
{
    s.last_equilibrium.assign(y,y+n);
    s.last_equilibrium_eigenvalues.clear();
    if(ev)s.last_equilibrium_eigenvalues.assign(ev,ev+2*n);
    /* A delay window has no eigenvalue list; its minus count is only a display placeholder. */
    s.last_equilibrium_stability=(cp+rp>0)?((ev && cm+rm>0)?"saddle":"unstable"):"stable";
    create_eq_box(s.session,cp,cm,rp,rm,im,y,ev,n);
}

/* main fixed point finder */ 
xpp::Result<> do_sing(xpp::AnalysisParts &s, double *x, double eps, double err, double big, int maxit, int n, int *ierr, double *stabinfo)
{
 xpp::FirstError failure; /* an eigenvector or a manifold's */
 int i;
 xpp::Color oldcol,dummy;
 int pr;
 double oldt=s.numerics->delta_t;
 char ch;
 Equilibrium q;
 s.manifolds->ic_flag=0;
 s.manifolds->count=0;
 auto found=find_equilibrium(s,q,x,eps,err,big,maxit,n,ierr);
 if(!found)return std::unexpected(found.error());
 if(*found==SingStatus::no_root)
  return std::unexpected(newton_error(s,q.run,q.old_x));
 DING;
 if(*found==SingStatus::no_eigenvalues)
  return xpp::fail("equilibrium","Could not compute eigenvalues",command_place());
 const int rp=q.rp,rn=q.rn,cp=q.cp,cn=q.cn,im=q.im,pose=q.pose,nege=q.nege;
 const int bpos=q.bpos,bneg=q.bneg;
 const double bigpos=q.bigpos,bigneg=q.bigneg;
 double *work=q.work,*oldwork=q.oldwork,*eval=q.eval,*b=q.b,*bp=q.bp;
 int *ipivot=q.ipivot.data();
/* succesfully computed evals now lets work with them */
ch='n';
if(!s.numerics->par_fol)
{
 ch=s.numerics->equilibria.print_eigenvalues?'y':'n';
 
}
 pr=0;

 if(ch=='y')
 {
  xpp::log(XPP_LOG_INFO, "\n Eigenvalues:\n");
  pr=1;
  for(i=0;i<n;i++)
   xpp::log(XPP_LOG_INFO, " {:f}  +  i  {:f} \n",eval[2*i],eval[2*i+1]);
}
 mark_equilibrium(s,{x,static_cast<std::size_t>(n)},equilibrium_symbol(q));
 
 *stabinfo=(cp+rp)+(cn+rn)/1000.0;
 
 record_equilibrium(s,cp,cn,rp,rn,im,x,eval,n);
 if(((rp==1)||(rn==1))&&(n>1))
 {
 ch='n';
 if(!s.numerics->par_fol)
 {
  ch=s.numerics->equilibria.draw_invariant_sets?'y':'n';
   }
  if((ch=='y')||(s.numerics->par_fol&&s.numerics->shoot))
  {
   oldt=s.numerics->delta_t;
  
   if(rp==1)
   {
     const xpp::Result<> evec=get_evec(s,work,oldwork,b,bp,n,maxit,err,ipivot,eval[2*pose]);
     if(evec)
     {
     change_current_color(s,s.colors.unstable_manifold,&oldcol);
     pr_evec(s,x,b,n,pr,eval[2*pose],1);
      s.numerics->delta_t=fabs(s.numerics->delta_t);
      failure.keep(shoot(s,bp,x,b,1));
      failure.keep(shoot(s,bp,x,b,-1));
     change_current_color(s,oldcol,&dummy);

     }
     else
       failure.keep(evec);
   }
   if(rn==1)
   {
     
     const xpp::Result<> evec=get_evec(s,work,oldwork,b,bp,n,maxit,err,ipivot,eval[2*nege]);
     if(evec)
     {
        change_current_color(s,s.colors.stable_manifold,&oldcol);
	pr_evec(s,x,b,n,pr,eval[2*nege],-1);
      s.numerics->delta_t=-fabs(s.numerics->delta_t);
      failure.keep(shoot(s,bp,x,b,1));
      failure.keep(shoot(s,bp,x,b,-1));
        change_current_color(s,oldcol,&dummy);
     }
     else
       failure.keep(evec);
   }
    s.numerics->delta_t=oldt;
  }
 }  /* end of normal shooting stuff */

 /* strong (un) stable manifold calculation  
    only one-d manifolds calculated */
 /* lets check to see if it is relevant */
 if(((rn>1)&&(bneg>=0))||((rp>1)&&(bpos>=0))) {
   ch='n';
   if(!s.numerics->par_fol)
     {
       ch=s.numerics->equilibria.draw_strong_sets?'y':'n';
     }

   if((ch=='y')||(s.numerics->par_fol&&s.numerics->shoot))
     {
       oldt=s.numerics->delta_t;

	 if((rp>1)&&(bpos>=0)) /* then there is a strong unstable */
	 {
	   xpp::log(XPP_LOG_INFO, "strong unstable {:g} \n",bigpos);
	   const xpp::Result<> evec=get_evec(s,work,oldwork,b,bp,n,maxit,err,ipivot,bigpos);
     if(evec)
	     {
	       change_current_color(s,s.colors.unstable_manifold,&oldcol);
	       pr_evec(s,x,b,n,pr,bigpos,1);
	       s.numerics->delta_t=fabs(s.numerics->delta_t);
	       failure.keep(shoot(s,bp,x,b,1));
	       failure.keep(shoot(s,bp,x,b,-1));
	       change_current_color(s,oldcol,&dummy);
	       
	     }
	   else
	     failure.keep(evec);   
	 }
	 
     if((rn>1)&&(bneg>=0)) /* then there is a strong stable */
	 {
	   xpp::log(XPP_LOG_INFO, "strong stable {:g} \n",bigneg);
	   const xpp::Result<> evec=get_evec(s,work,oldwork,b,bp,n,maxit,err,ipivot,bigneg);
     if(evec)
	     {
	       change_current_color(s,s.colors.stable_manifold,&oldcol);
	       pr_evec(s,x,b,n,pr,bigneg,-1);
	       s.numerics->delta_t=-fabs(s.numerics->delta_t);
	       failure.keep(shoot(s,bp,x,b,1));
	       failure.keep(shoot(s,bp,x,b,-1));
	       change_current_color(s,oldcol,&dummy);
	     }
	   else
	     failure.keep(evec);

	 }
     }
        s.numerics->delta_t=oldt;
 }

 return failure.result();
}

Result<> save_batch_shoot(AnalysisParts &s,std::string_view file,const RunReport &report)
{
  if(s.manifolds->count<1)return {};
  const double olddt=s.numerics->delta_t;
  /* every branch starts at the saddle's time, as the drawn ones do; the session's clock is put back after */
  const double begun=s.data_store->current_time;
  const auto result=[&]() -> Result<> {
    std::vector<double> x(s.model().neq);
    s.numerics->storflag=true;
    for(int k=0;k<s.manifolds->count;++k){
      std::copy(s.manifolds->ic[k].begin(),s.manifolds->ic[k].end(),x.begin());
      if(s.manifolds->type[k]==0)continue;
      const bool unstable=s.manifolds->type[k]>0;
      s.numerics->delta_t=unstable?fabs(olddt):-fabs(olddt);
      s.data_store->current_time=BRANCH_START_TIME;
      const BranchStoreFrom branch(s);
      if(const auto run=integrate_from(s,x.data(),report);!run)return std::unexpected(run.error());
      if(job::cancelled())return {};
      const std::string name=files::output_name(file,".dat",xpp::format("eigen{}-{}",k,unstable?"unstable":"stable"));
      Result<> opened;
      const std::unique_ptr<Sink> writer=open_sink_asking(*s.model().fs,name,false,&opened);
      if(!opened)return opened;
      if(!writer)return replace_declined("equilibrium.export", name, command_place());
      if(const auto saved=save_mytable_data(s,*writer);!saved)return saved;
    }
    return {};
  }();
  s.numerics->delta_t=olddt;
  s.data_store->current_time=begun;
  return result;
}
xpp::Result<> shoot_this_now(xpp::AnalysisParts &s) /* this uses the current labeled saddle point stuff to integrate */
{
  xpp::FirstError failure;
  int i,k,type;
  xpp::Color oldcol,dummy;
  double olddt;
  std::vector<double> x(s.model().node);
  if(s.manifolds->count<1)return {};
  olddt=s.numerics->delta_t;

  for(k=0;k<s.manifolds->count;k++){
    for(i=0;i<s.model().node;i++)
      x[i]=s.manifolds->ic[k][i];
    
    type=s.manifolds->type[k];
    if(type>0){
       change_current_color(s,s.colors.unstable_manifold,&oldcol);
       s.numerics->delta_t=fabs(s.numerics->delta_t);
       failure.keep(shoot_easy(s,x.data()));
       change_current_color(s,oldcol,&dummy);
    }
    if(type<0){
      change_current_color(s,s.colors.stable_manifold,&oldcol);
       s.numerics->delta_t=-fabs(s.numerics->delta_t);
       failure.keep(shoot_easy(s,x.data()));
       change_current_color(s,oldcol,&dummy);
    }
  }
  s.numerics->delta_t=olddt;
  return failure.result();
}

xpp::Result<EquilibriumNear> equilibrium_near(const xpp::AnalysisParts &s, EquilibriumModel &model, std::span<const double> start)
{
 const int n=static_cast<int>(start.size());
 const auto &eq=s.numerics->equilibria;
 Equilibrium q;
 EquilibriumNear root;
 root.x.assign(start.begin(),start.end());
 int ierr=0;
 auto found=find_equilibrium(model,q,root.x.data(),eq.jacobian_step,eq.newton_tolerance,eq.search_limit,eq.max_iterations,n,&ierr,true);
 if(!found)return std::unexpected(found.error());
 if(*found==SingStatus::no_eigenvalues)return xpp::fail("equilibrium","Could not compute eigenvalues",command_place());
 root.found=q.run.end==NewtonEnd::converged;
 root.re.resize(static_cast<std::size_t>(n));
 root.im.resize(static_cast<std::size_t>(n));
 for(int i=0;i<n;i++){
  root.re[static_cast<std::size_t>(i)]=q.eval[2*i];
  root.im[static_cast<std::size_t>(i)]=q.eval[2*i+1];
 }
 return root;
}

/* fixed point with no requests and store manifolds */ 
xpp::Result<> do_sing_info(xpp::AnalysisParts &s, double *x, double eps, double err, double big, int maxit, int n, double *er, double *em, int *ierr)
{
 xpp::FirstError failure; /* report a failed manifold through the calling command */
 Equilibrium q;
 s.manifolds->ic_flag=0;
 s.manifolds->count=0;
 auto found=find_equilibrium(s,q,x,eps,err,big,maxit,n,ierr);
 if(!found)return std::unexpected(found.error());
 if(*found!=SingStatus::found)return {};
 const int rp=q.rp,rn=q.rn,pose=q.pose,nege=q.nege;
 double *work=q.work,*oldwork=q.oldwork,*eval=q.eval,*b=q.b,*bp=q.bp;
 int *ipivot=q.ipivot.data();
 const int pr=0;
 for(int i=0;i<n;i++)
 {
  er[i]=eval[2*i];
  em[i]=eval[2*i+1];
 }
 mark_equilibrium(s,{x,static_cast<std::size_t>(n)},equilibrium_symbol(q));

 if(n>1)
 {
   /* an eigenvector that cannot be found only leaves out its manifold */
   auto manifold=[&](double eigenvalue,int type){
     if(const xpp::Result<> evec=get_evec(s,work,oldwork,b,bp,n,maxit,err,ipivot,eigenvalue);evec)
       pr_evec(s,x,b,n,pr,eigenvalue,type);
     else
       failure.keep(evec);
   };
   if(rp==1)manifold(eval[2*pose],1);
   if(rn==1)manifold(eval[2*nege],-1);
 }

 return failure.result();
}

void pr_evec(xpp::AnalysisParts &s, double *x, double *ev, int n, int pr, double eval, int type)
{

 int i;
 double d=fabs(s.numerics->delta_t)*.1;
 s.manifolds->ic_flag=1;
 if(s.manifolds->count<7){
   const std::size_t room=static_cast<std::size_t>(std::max(n,s.model().node));
   s.manifolds->ic[s.manifolds->count].assign(room,0.0);
   s.manifolds->ic[s.manifolds->count+1].assign(room,0.0);
   for(i=0;i<n;i++){
     s.manifolds->ic[s.manifolds->count][i]=x[i]+d*ev[i];
     s.manifolds->type[s.manifolds->count]=type;
     s.manifolds->ic[s.manifolds->count+1][i]=x[i]-d*ev[i];
     s.manifolds->type[s.manifolds->count+1]=type;
   }
   s.manifolds->count+=2;
 }
 if(pr==0)return;
}

xpp::Result<> get_evec(xpp::AnalysisParts &s, double *a, double *anew, double *b, double *bp, int n, int maxit, double err, int *ipivot, double eval)
{
    int j,iter,jmax,ierr;
    double temp;
    double zz=fabs(eval);
    if(zz<err)zz=err;
    ierr=0;
    for(j=0;j<n*n;j++){
    anew[j]=a[j];
    }
    for(j=0;j<n;j++)
    anew[j*(1+n)]=anew[j*(1+n)]-eval-err*err*zz;

    xpp::lu_factor(anew,n,n,ipivot,&ierr);
    if(ierr!=-1)
      return xpp::fail("equilibrium",xpp::format("No eigenvector for the eigenvalue {}: the Jacobian shifted by it is singular ({})",
                       xpp::number(eval),named_settings(s.session_parts,{"equilibria.newton.tolerance"})),settings_place(s.model(),{"equilibria.newton.tolerance"}));
    for(j=0;j<n;j++)
    {
     b[j]=1+.1*s.random.uniform();
     bp[j]=b[j];
    }
     iter=0;
     ierr=0;
     while(1)
     {
      xpp::lu_solve(anew,n,n,ipivot,b);
      temp=fabs(b[0]);
      jmax=0;

      for(j=0;j<n;j++)
      {

        if(fabs(b[j])>temp)
        {
         temp=fabs(b[j]);
	 jmax=j;

	}
      }
      temp=b[jmax];
      for(j=0;j<n;j++)
       b[j]=b[j]/temp;
      temp=0.0;
      for(j=0;j<n;j++)
      {
       temp=temp+fabs(b[j]-bp[j]);
       bp[j]=b[j];
      }
      if(temp<err)break;
      iter++;
      if(iter>maxit)
        return xpp::fail("equilibrium",xpp::format("No eigenvector for the eigenvalue {}: the inverse iteration exceeded {} with the last change {} not below {}",
                         xpp::number(eval),named_settings(s.session_parts,{"equilibria.newton.max_iterations"}),xpp::number(temp),named_settings(s.session_parts,{"equilibria.newton.tolerance"})),
                         settings_place(s.model(),{"equilibria.newton.max_iterations","equilibria.newton.tolerance"}));
     }
    {
      temp=fabs(b[0]);
      jmax=0;
      for(j=0;j<n;j++)
	{ 
	  if(fabs(b[j])>temp)
	    {
	      temp=fabs(b[j]);
	      jmax=j;
	    }
	}
      temp=b[jmax];
      for(j=0;j<n;j++)b[j]=b[j]/temp;
    }
     return {};
  }

/* getjac: XPPAUT 8.0 gear.c:996: Jacobian by differencing */
void numerical_jacobian(EquilibriumModel &model, double *x, double *y, double eps, double *dermat, int n, bool central)
{
  const bool discrete=model.discrete();
  model.rhs(x,y);
  if(discrete)
    for(int i=0;i<n;i++)y[i]=y[i]-x[i];
  model.jacobian(x,y,eps,{xpp::JacobianLayout::RowMajor,0,0,discrete,central},dermat);
}

int worst_residual(const double *f, int n)
{
 int k=0;
 for(int i=1;i<n;i++)
   if(fabs(f[i])>fabs(f[k]))k=i;
 return k;
}

namespace {
void newton(EquilibriumModel &model, double *x, double err, double eps, double big, double *work, NewtonRun &run, int maxit, int n)
{
 int i,iter,info;
 std::vector<int> ipivot(static_cast<std::size_t>(n));
 double *y,*dermat,*dely;
 double r;
 dermat=work;
 y=dermat+n*n;
 dely=y+n;
 iter=0;
 run=NewtonRun{};
 auto stop=[&](NewtonEnd end){
   run.end=end;
   run.iterations=iter;
   run.worst=worst_residual(y,n);
 };
 
 while(1)
 {
   if(model.stopped()){ /* Escape, or "/" ending the search (the model noted it) */
     stop(NewtonEnd::cancelled);
     return;
   }

  numerical_jacobian(model,x,y,eps,dermat,n);
  if(model.failed())
  {
   stop(NewtonEnd::step_error);
   return;
  }
  xpp::lu_factor(dermat,n,n,ipivot.data(),&info);
  if(info!=-1)
  {
   stop(NewtonEnd::singular_jacobian);
   return;
  }
  for(i=0;i<n;i++)dely[i]=y[i];
  xpp::lu_solve(dermat,n,n,ipivot.data(),dely);
  r=0.0;
  for(i=0;i<n;i++)
  {
   x[i]=x[i]-dely[i];
   r=r+fabs(dely[i]);
  }
  run.change=r;
  if(r<err)
  {
     numerical_jacobian(model,x,y,eps,dermat,n,true); /* the eigenvalues' Jacobian, accurate to the solve (W967) */
     if(model.discrete())
     for(i=0;i<n;i++)dermat[i*(n+1)]+=1.0;
     run.iterations=iter+1;
     return; /* success !! */
  }
  if((r/static_cast<double>(n))>big)
  {
   stop(NewtonEnd::left_box);
   return;
   }
   iter++;
   if(iter>maxit)
   {
    stop(NewtonEnd::max_iterates);
    return;
   }
 }
}
}

/* rooter: XPPAUT 8.0 gear.c:1058: Newton iteration for a root, with a pivoted LU */
xpp::Result<> newton_iterate(EquilibriumModel &model, double *x, double err, double eps, double big, double *work, NewtonRun &run, int maxit, int n)
{
 const std::vector<double> start(x,x+n);
 try {
   newton(model,x,err,eps,big,work,run,maxit,n);
 } catch (const xpp::JacobianFailed &failed) {
   std::copy(start.begin(),start.end(),x);
   return std::unexpected(failed.error);
 }
 if(model.failed()){
   std::copy(start.begin(),start.end(),x);
   return std::unexpected(model.take_failure());
 }
 return {};
}

xpp::Result<> newton_iterate(xpp::AnalysisParts &s, double *x, double err, double eps, double big, double *work, NewtonRun &run, int maxit, int n, double time)
{
 const auto model=session_equilibrium_model(s,n,time);
 return newton_iterate(*model,x,err,eps,big,work,run,maxit,n);
}

namespace {
/* the Session's own right-hand side and Jacobian, and its front end's keys */
class SessionEquilibriumModel final : public EquilibriumModel {
public:
  SessionEquilibriumModel(AnalysisParts &s,int n,double time) : s_(s), n_(n), time_(time) { job::compute_begin(); } /* what Escape stops (xpp_job.h) */
  ~SessionEquilibriumModel() override { job::compute_end(); }
  void rhs(const double *x,double *f) override { s_.integrator->rhs(time_,x,f,n_); }
  void jacobian(const double *x,const double *f0,double eps,const JacobianForm &form,double *out) override
  {
    xpp::jacobian(s_,time_,x,f0,n_,eps,form,out);
  }
  bool discrete() const override { return xpp::solver_info(s_.numerics->method).traits.discrete; }
  bool stopped() override
  {
    if(!program.interactive)return false;
    const char ch=my_abort();
    if(ch=='/')s_.numerics->endsing=true;
    if(ch=='p')s_.numerics->pauser=true;
    return ch==27||ch=='/';
  }
  bool failed() const override { return s_.parser.step_error.has_value(); }
  Error take_failure() override { return take_step_error(s_).error(); }
private:
  AnalysisParts &s_;
  int n_;
  double time_; /* the t the right-hand side is evaluated at */
};
} // namespace

std::unique_ptr<EquilibriumModel> session_equilibrium_model(xpp::AnalysisParts &s, int n, double time)
{
 return std::make_unique<SessionEquilibriumModel>(s,n,time);
}
} // namespace xpp
