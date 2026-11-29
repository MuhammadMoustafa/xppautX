#include <algorithm>
#include <functional>
#include "odesol2.h"
#include "solver.h"
#include "jacobian.h"
#include "run_parts.h"
#include "expr.h"
#include "integrate.h"
#include "storage.h"
#include <stdlib.h> 
#include <stdio.h>
#include <math.h>
#include <memory>
#include <optional>
#include <span>
#include <vector>
#include "flags.h"
#include "markov.h"
#include "delay_handle.h"
#include "xpp_job.h"
#include "model.h"
#include "xpp_math.h"
#include "xpp_error.h"

namespace xpp {



constexpr double coefp[]={ 6.875/3.00,-7.375/3.00,4.625/3.00,-.375},
       coefc[]={ .375,2.375/3.00,-.625/3.00,0.125/3.00 };
namespace {
/* Adams-Bashforth-Moulton's parts of its work: the four last right-hand
   sides (y_p), the four start-up states (y_s) and the prediction */
struct AbmWork {
  double *y_s[4],*y_p[4],*ypred;
  AbmWork(double *work, int neq)
  {
    for(int i=0;i<4;i++){
      y_p[i]=work+(4+i)*neq;
      y_s[i]=work+(8+i)*neq;
    }
    ypred=work+3*neq;
  }
};

int adams_bashforth_moulton(xpp::RunParts &s, double *y, double *t, double dt, int neq, const AbmWork &w);
}

constexpr double symp_b[]={7/24.,.75,-1./24};
constexpr double symp_B[]={2/3.,-2./3.,1.0};

namespace {
/* nt steps of a fixed-step method, storing the delays after each: its
   plain step, or, when the model has flags, the step that also checks
   them (flags.cpp's one_flag_steps). discrete, euler, modified_euler_steps and
   runge_kutta_fixed differ only in step(dtt), one step of length dtt. */
template <class Step>
int fixed_steps(xpp::RunParts &s, double *y, int nt, int neq, double *tim, int *istart, double dt, Step step)
{
  /* the flags' callable is built once per call, and only for a model with flags: a plain run allocates nothing */
  const bool flagged=s.model().flag_count()!=0;
  const std::function<void(double)> f=flagged?std::function<void(double)>(step):std::function<void(double)>{};
  for(int i=0;i<nt;i++){
    if(flagged)one_flag_steps(s,y,neq,tim,istart,dt,f);
    else step(dt);
    stor_delay(s,y);
    if(s.parser.step_error||xpp::job::cancelled())break;
  }
  return(0);
}
}

/* my first symplectic integrator */

/* symplect3: third-order symplectic step (odesol2.cpp) */
int symplectic_third_order(xpp::RunParts &s, double *y, double *tim, double dt, int nt, int neq, int *istart, double *work)
{
 if(s.model().flag_count()==0){ 
   for(int i=0;i<nt;i++){
     one_step_symp(s,y,dt,work,neq,tim);
     if(xpp::job::cancelled())break;
   }
   stor_delay(s,y);
   return(0);
 }
 return fixed_steps(s,y,nt,neq,tim,istart,dt,
   [&](double dtt){ one_step_symp(s,y,dtt,work,neq,tim); });
}

/*   DISCRETE    */

int discrete(xpp::RunParts &s, double *y, double *tim, double dt, int nt, int neq, int *istart, double *work)
{
  return fixed_steps(s,y,nt,neq,tim,istart,dt,
    [&](double dtt){ one_step_discrete(s,y,dtt,work,neq,tim); });
}

/* Backward Euler  */

int bak_euler(xpp::RunParts &s, double *y, double *tim, double dt, int nt, int neq, int *istart, double *work)
{
 int i,j;
  double *jac,*yg,*yp,*yp2,*errvec;
  yp=work;
  yg=yp+neq;
  errvec=yg+neq;
  yp2=errvec+neq;
  jac=yp2+neq;
  if(s.model().flag_count()==0){
    for(i=0;i<nt;i++)
      {
	
	if((j=one_bak_step(s,y,tim,dt,neq,yg,yp,yp2,errvec,jac,istart))!=0)
	  return(j);
	stor_delay(s,y);
	if(xpp::job::cancelled())break;
      }
    return(0);
  }
 for(i=0;i<nt;i++)
      {
	
	if((j=one_flag_step_backeul(s,y,tim,dt,neq,yg,yp,yp2,
				    errvec,jac,istart))!=0)
	  return(j);
	stor_delay(s,y);
	if(xpp::job::cancelled())break;
      }
    return(0);
}

int one_bak_step(xpp::RunParts &s, double *y, double *t, double dt, int neq, double *yg, double *yp, double *yp2, double *errvec, double *jac, int *istart)
{
  int i;
  double err=0.0,err1=0.0;
  
  int iter=0,info;
  xpp::BlockLu &lu=s.solver_work->lu;
  const auto form=xpp::model_jacobian_form(s,neq);
  int ml=form.lower,mr=form.upper,mt=ml+mr+1;
  set_wieners(s,dt,y,*t);
  *t=*t+dt;
  s.integrator->rhs(*t,y,yp2,neq);
  for(i=0;i<neq;i++)yg[i]=y[i];
  while(1)
    {
      err1=0.0;
      err=0.0;
      s.integrator->rhs(*t,yg,yp,neq);
      for(i=0;i<neq;i++){
	errvec[i]=yg[i]-.5*dt*(yp[i]+yp2[i])-y[i];
	err1+=fabs(errvec[i]);
      }
      get_the_jac(s,*t,yg,yp,jac,neq,s.numerics->equilibria.jacobian_step,-.5*dt);
      if(s.numerics->cv_bandflag){
	for(i=0;i<neq;i++)
	  jac[i*mt+ml]+=1;
	xpp::band_factor(jac,ml,mr,neq);
        xpp::band_solve(jac,errvec,ml,mr,neq);
      }
      else {
      for(i=0;i<neq;i++)jac[i*neq+i]+=1.0;
      lu.factor(jac,neq,neq,s.model().subsystems,&info);
      if(info!=-1)
	{
	  s.solver_work->stop={*t,dt,info,iter};
	  return(NEWTON_SINGULAR);
	}
      lu.solve(jac,neq,errvec);
      }
      for(i=0;i<neq;i++){
	err+=fabs(errvec[i]);
	yg[i]-=errvec[i];
      }
      if(err<s.numerics->eul_tol||err1<s.numerics->eul_tol){
	for(i=0;i<neq;i++)y[i]=yg[i];
	return(0);
      }
      iter++;
      if(iter>s.numerics->max_eul_iter){
	s.solver_work->stop={*t,dt,xpp::largest_magnitude(errvec,neq),iter};
	return(NEWTON_NO_CONVERGENCE);
      }
    }
}

void one_step_discrete(xpp::RunParts &s, double *y, double dt, double *yp, int neq, double *t)
{
  int j;
   set_wieners(s,dt,y,*t);
     s.integrator->rhs(*t,y,yp,neq);
     *t=*t+dt;
     for(j=0;j<neq;j++){y[j]=yp[j];
     }

}

void one_step_symp(xpp::RunParts &s, double *y, double h, double *f, int n, double *t)
{
  int k,j;
  for(k=0;k<3;k++){
    for(j=0;j<n;j+=2)
      y[j]+=(h*symp_b[k]*y[j+1]);
    s.integrator->rhs(*t,y,f,n);
    for(j=0;j<n;j+=2)
      y[j+1]+=(h*symp_B[k]*f[j+1]);
  }
  *t+=h;
}

void one_step_euler(xpp::RunParts &s, double *y, double dt, double *yp, int neq, double *t)
{
   
 int j;

   set_wieners(s,dt,y,*t);
   s.integrator->rhs(*t,y,yp,neq);
   *t+=dt;
   for(j=0;j<neq;j++)y[j]=y[j]+dt*yp[j];
}

void one_step_rk4(xpp::RunParts &s, double *y, double dt, double *yval[3], int neq, double *tim)
{
 int i;
 double t=*tim,t1,t2;
 set_wieners(s,dt,y,t);
 s.integrator->rhs(t,y,yval[1],neq);
 for(i=0;i<neq;i++)
   {
     yval[0][i]=y[i]+dt*yval[1][i]/6.00;
     yval[2][i]=y[i]+dt*yval[1][i]*0.5;
  }
  t1=t+.5*dt;
  s.integrator->rhs(t1,yval[2],yval[1],neq);
  for(i=0;i<neq;i++)
    {
      yval[0][i]=yval[0][i]+dt*yval[1][i]/3.00;
      yval[2][i]=y[i]+.5*dt*yval[1][i];
    }
 s.integrator->rhs(t1,yval[2],yval[1],neq);
 for(i=0;i<neq;i++)
   {
     yval[0][i]=yval[0][i]+dt*yval[1][i]/3.000;
     yval[2][i]=y[i]+dt*yval[1][i];
   }
 t2=t+dt;
 s.integrator->rhs(t2,yval[2],yval[1],neq);
 for(i=0;i<neq;i++)y[i]=yval[0][i]+dt*yval[1][i]/6.00;
 *tim=t2;
}

void one_step_heun(xpp::RunParts &s, double *y, double dt, double *yval[2], int neq, double *tim)
{
 int i;
 double t=*tim,t1;
  set_wieners(s,dt,y,*tim);
  s.integrator->rhs(t,y,yval[0],neq);
  for(i=0;i<neq;i++)yval[0][i]=dt*yval[0][i]+y[i];
  t1=t+dt;
  s.integrator->rhs(t1,yval[0],yval[1],neq);
  for(i=0;i<neq;i++)y[i]=.5*(y[i]+yval[0][i]+dt*yval[1][i]);
  *tim=t1;
}

/*  Euler  */

int euler(xpp::RunParts &s, double *y, double *tim, double dt, int nt, int neq, int *istart, double *work)
{
  return fixed_steps(s,y,nt,neq,tim,istart,dt,
    [&](double dtt){ one_step_euler(s,y,dtt,work,neq,tim); });
}

/* Modified Euler  */

/* mod_euler: modified Euler (odesol2.cpp) */
int modified_euler_steps(xpp::RunParts &s, double *y, double *tim, double dt, int nt, int neq, int *istart, double *work)
{
 double *yval[2];

 yval[0]=work;
 yval[1]=work+neq;
 return fixed_steps(s,y,nt,neq,tim,istart,dt,
   [&](double dtt){ one_step_heun(s,y,dtt,yval,neq,tim); });
}

/*  Runge Kutta    */

/* rung_kut: fixed-step Runge-Kutta (odesol2.cpp) */
int runge_kutta_fixed(xpp::RunParts &s, double *y, double *tim, double dt, int nt, int neq, int *istart, double *work)
{
 double *yval[3];

 yval[0]=work;
 yval[1]=work+neq;
 yval[2]=work+neq+neq;

 return fixed_steps(s,y,nt,neq,tim,istart,dt,
   [&](double dtt){ one_step_rk4(s,y,dtt,yval,neq,tim); });
}

/*   ABM   */

int adams(xpp::RunParts &s, double *y, double *tim, double dt, int nstep, int neq, int *ist, double *work)
{
  int istart=*ist,i,istpst,k,ik,n;
  int irk;
  double *work1;
  double x0=*tim,xst=*tim;
  work1=work;
 const AbmWork w(work,neq);
 if(istart==1)
 goto n20;
 if(istart>1) goto n350;
 istpst=0;
 goto n400;

n20:

 x0=xst;
 s.integrator->rhs(x0,y,w.y_p[3],neq);
 for(k=1;k<4;k++)
 {
  runge_kutta_fixed(s,y,&x0,dt,1,neq,&irk,work1);
  stor_delay(s,y);
  for(i=0;i<neq;i++)w.y_s[3-k][i]=y[i];
  s.integrator->rhs(x0,y,w.y_p[3-k],neq);
 }
 istpst=3;
 if(istpst<=nstep) goto n400;
  ik=4-nstep;
  for(i=0;i<neq;i++)y[i]=w.y_s[ik-1][i];
  xst=xst+nstep*dt;
  istart=ik;
  goto n1000;

n350:

  ik=istart-nstep;
  if(ik<=1)goto n370;
  for(i=0;i<neq;i++)y[i]=w.y_s[ik-1][i];
  xst=xst+nstep*dt;
  istart=ik;
  goto n1000;

n370:
  for(i=0;i<neq;i++)y[i]=w.y_s[0][i];
  if(ik==1){x0=xst+dt*nstep; goto n450; }

  istpst=istart-1;

n400:

  if(istpst==nstep) goto n450;
  for(n=istpst+1;n<nstep+1;n++) {
    set_wieners(s,dt,y,x0);
   adams_bashforth_moulton(s,y,&x0,dt,neq,w);
   stor_delay(s,y);
   if(xpp::job::cancelled())break;
 }

n450:
  istart=0;
  xst=x0;

n1000:

 *tim=*tim + nstep*dt;
 *ist=istart;
 return(0);
}

namespace {
/* abmpc: Adams-Bashforth-Moulton predictor-corrector (odesol2.cpp) */
int adams_bashforth_moulton(xpp::RunParts &s, double *y, double *t, double dt, int neq, const AbmWork &w)
{
 double x1,x0=*t;
 int i,k;
 for(i=0;i<neq;i++)
 {
  w.ypred[i]=0;
  for(k=0;k<4;k++)w.ypred[i]=w.ypred[i]+coefp[k]*w.y_p[k][i];
  w.ypred[i]=y[i]+dt*w.ypred[i];
 }

 for(i=0;i<neq;i++)
 for(k=3;k>0;k--)w.y_p[k][i]=w.y_p[k-1][i];
 x1=x0+dt;
 s.integrator->rhs(x1,w.ypred,w.y_p[0],neq);

 for(i=0;i<neq;i++)
 {
  w.ypred[i]=0;
  for(k=0;k<4;k++)w.ypred[i]=w.ypred[i]+coefc[k]*w.y_p[k][i];
  y[i]=y[i]+dt*w.ypred[i];
 }
   *t=x1;
 s.integrator->rhs(x1,y,w.y_p[0],neq);
 
 return(1);
 
}
} // namespace

/* this is rosenbrock_steps  - rosenbock step 
    This uses banded routines as well */
/* rb23: XPPAUT 8.0 odesol2.c:470: Rosenbrock step, flag-aware (rosen without flags) */
int rosenbrock_driver(xpp::RunParts &s, double *y,double *tstart,double tfinal,
 int *istart,int n,double *work,int *ierr)
{
int out =-1;
 if(s.model().flag_count()==0)
 {
   out = rosenbrock_steps(s,y,tstart,tfinal,istart,n,work,ierr);
 }
 else
 {
   out = one_flag_step_rosen(s,y,tstart,tfinal,istart,n,work,ierr);
 }
 return(out);
}
 
/* rosen: XPPAUT 8.0 odesol2.c:485: Rosenbrock step, banded routines as well */
int rosenbrock_steps(xpp::RunParts &s, double *y,double *tstart,double tfinal,
int *istart,int n,double *work,int *ierr)
{
 double &htry=s.integrator->rosen_htry; /* the step the last call ended with */
 double epsjac=s.numerics->equilibria.jacobian_step;
 double eps=1e-15,hmin,hmax;
 double tdir=1,t0=*tstart,t=t0;
 double atol=s.numerics->absolute_tolerance,rtol=s.numerics->relative_tolerance;
 double sqrteps=sqrt(eps);
 double thresh=atol/rtol,absh,h;
 double d=1/(2.+sqrt(2.)),e32=6.+sqrt(2.),tnew;
 /*double ninf;  Is this needed?*/
 const auto form=xpp::model_jacobian_form(s,n);
 int i,done=0,info,ml=form.lower,mr=form.upper,mt=ml+mr+1,entries=xpp::jacobian_entries(n,form);
 int nofailed;
 xpp::BlockLu &lu=s.solver_work->lu;
 double temp,err,tdel;
 double *k1,*k2,*k3,*f0,*f1,*f2,*dfdt,*ynew,*dfdy;
 *ierr=1;
 k1=work;
 k2=k1+n;
 k3=k2+n;
 f0=k3+n;
 f1=f0+n;
 f2=f1+n;
 dfdt=f2+n;
 ynew=dfdt+n;
 dfdy=ynew+n;

 if(t0>tfinal)tdir=-1;
 hmax=fabs(tfinal-t);
 if(*istart==1)
   htry=hmax;
 s.integrator->rhs(t0,y,f0,n);
 hmin=16*eps*fabs(t);
 absh = std::min(std::max(htry, hmin), hmax);
 while(!done)
   {
     nofailed=1;
     hmin = 16*eps*fabs(t);
     absh = std::min(std::max(absh, hmin), hmax);
     h = tdir * absh;
     if(1.1*absh >= fabs(tfinal - t)){
       h = tfinal - t;
       absh = fabs(h);
       done = 1;
     }
     get_the_jac(s,t,y,f0,dfdy,n,epsjac,1.0);
     tdel = (t + tdir*std::min(absh,sqrteps*std::max(fabs(t+h),fabs(t)))) - t;
     s.integrator->rhs(t+tdel,y,f1,n);
     for(i=0;i<n;i++)
       dfdt[i]=(f1[i]-f0[i])/tdel;
     while(1){ /* advance a step  */
     for(i=0;i<entries;i++)
	 dfdy[i]=-h*d*dfdy[i];
       for(i=0;i<n;i++)
	 k1[i]=f0[i]+(h*d)*dfdt[i];
       if(s.numerics->cv_bandflag){
	  for(i=0;i<n;i++)
	 dfdy[i*mt+ml]+=1;
        
	 xpp::band_factor(dfdy,ml,mr,n);
	 xpp::band_solve(dfdy,k1,ml,mr,n);
       }
       else{
	  for(i=0;i<n;i++)
	 dfdy[i*n+i]+=1;
	
	 lu.factor(dfdy,n,n,s.model().subsystems,&info);
	 lu.solve(dfdy,n,k1);
       }
       for(i=0;i<n;i++)
	 ynew[i]=y[i]+.5*h*k1[i];
       s.integrator->rhs(t+.5*h,ynew,f1,n);
       for(i=0;i<n;i++)
	 k2[i]=f1[i]-k1[i];
       if(s.numerics->cv_bandflag)
	 xpp::band_solve(dfdy,k2,ml,mr,n);
       else
	 lu.solve(dfdy,n,k2);
       for(i=0;i<n;i++){
	 k2[i]=k2[i]+k1[i];
	 ynew[i]=y[i]+h*k2[i];
       }
       tnew=t+h;
       s.integrator->rhs(tnew,ynew,f2,n);
       for(i=0;i<n;i++)
	 k3[i]=f2[i] - e32*(k2[i] - f1[i]) - 2*(k1[i] - f0[i]) + (h*d)*dfdt[i];
       if(s.numerics->cv_bandflag)
	 xpp::band_solve(dfdy,k3,ml,mr,n);
       else
	 lu.solve(dfdy,n,k3);
       /*ninf=0;  This is not used anywhere?
       */
       err=0.0;
       for(i=0;i<n;i++){
	 temp=std::max(thresh,std::max(fabs(ynew[i]),fabs(y[i])));
	 temp=fabs(k1[i]-2*k2[i]+k3[i])/temp;
	 if(err<temp)err=temp;
       }
       err=err*(absh/6);
       if(err>rtol){
	 if(absh<=hmin){
	   /* the variable whose error is the largest (f1 is free: the step ends) */
	   for(i=0;i<n;i++)
	     f1[i]=fabs(k1[i]-2*k2[i]+k3[i])/std::max(thresh,std::max(fabs(ynew[i]),fabs(y[i])));
	   s.solver_work->stop={t,absh,xpp::largest_magnitude(f1,n),0};
           *ierr=-1;
	   return(-1);
	 }
	 absh = std::max(absh * std::max(xpp::math::pow(0.8*(rtol/err),1./3.),0.1), hmin);
	 h = tdir * absh;
	 nofailed=0;
	 done=0;
       }
       else {
	 break;
       }
     }
     if(nofailed==1){
       temp=1.25*xpp::math::pow(err/rtol,1./3.);
       if(temp>0.2)
	 absh=absh/temp;
       else
	 absh=5*absh;
     }
     t=tnew;
     for(i=0;i<n;i++){
       y[i]=ynew[i];
       f0[i]=f2[i];
     }
   }
 *tstart=t;
 htry=h;
 *istart=0;
 return(0);
}

 /* this assumes that yp is already computed; scal is the solver's factor
    (Backward Euler's -dt/2, rosenbrock_driver's 1) */
void get_the_jac(xpp::RunParts &s, double t,double *y,double *yp,
	    double *dfdy,int neq,double eps,double scal)
{
  const auto form=xpp::model_jacobian_form(s,neq);
  const int entries=xpp::jacobian_entries(neq,form);
  xpp::jacobian(s,t,y,yp,neq,eps,form,dfdy);
  for(int i=0;i<entries;i++)dfdy[i]*=scal;
}

} // namespace xpp
