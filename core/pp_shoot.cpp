#include "sweep_runs.h"
#include "model_parts.h"
#include "mykeydef.h"
#include "model.h"
#include "xpp_ui.h"
#include "storage.h"
#include "typed_values.h"
#include "xpp_math.h"
#include "pp_shoot.h"
#include "model_options.h"
#include "model_numerics.h"

#include "my_rhs.h"
#include "adj2.h"
#include "jacobian.h"

#include "expr.h"
#include "browse.h"
#include "integrate.h"
#include "xpp_job.h"

#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <optional>
#include <string>
#include <utility>
#include <vector>
#include <math.h>
#include <cstddef>
#include <expected>
#include <memory>
#include <span>
#include <string_view>
#include "getvar.h"
#include "delay_handle.h"
#include "colormap.h"
#include "expr_program.h"
#include "odex.h"
#include "analysis_parts.h"
#include "xpp_text.h"

namespace xpp {





/*   more general mixed boundary types   */

void do_bc(xpp::AnalysisParts &s, const double *y__0, double t0, const double *y__1, double t1, double *f, int n)
{
 int n0=s.model().prime_start;
 int i;

 setvar(s.parser,0,t0);
 setvar(s.parser,n0,t1);

 for(i=0;i<n;i++){
   setvar(s.parser,i+1,y__0[i]);
   setvar(s.parser,i+n0+1,y__1[i]);
 }
  fix_only(s);

  for(i=0;i<n;i++)f[i]=evaluate(s.parser,s.bcs[i].com);
}

xpp::Result<> compile_bvp(xpp::AnalysisParts &s)
{
 std::vector<Program> compiled(static_cast<std::size_t>(s.model().node));
 const int before_ncon=s.parser.ncon,before_nsym=s.parser.nsym;
 s.parser.ncon=s.model().ncon_start;
 s.parser.nsym=s.model().nsym_start;
 for(int i=0;i<s.model().node;i++){
   int length=0;
   if(add_expr(s.parser,s.bcs[static_cast<std::size_t>(i)].string.data(),compiled[static_cast<std::size_t>(i)].rpn,&length)){
     s.parser.ncon=before_ncon;
     s.parser.nsym=before_nsym;
     return fail("boundary",xpp::format("Bad syntax in boundary condition {}: {}",i+1,s.bcs[static_cast<std::size_t>(i)].string.data()),model_statement_place(s.model(),odex::Statement::Kind::Boundary,i));
   }
 }
 for(int i=0;i<s.model().node;i++)s.bcs[static_cast<std::size_t>(i)].com=std::move(compiled[static_cast<std::size_t>(i)]);
 return {};
}


xpp::Result<int> do_sh_range(xpp::AnalysisParts &s, double *ystart, double *yend, const xpp::RunReport &report)
{
 double parlo,parhi,dpar,temp;
 int npar,i,j;
 int side,cycle,icol;
 xpp::Color color;
 std::optional<xpp::Error> failure;

 swap_color(s,&color,0);
 parhi=s.shoot_range->phigh;
 parlo=s.shoot_range->plow;
 npar=s.shoot_range->steps;
 dpar=(parhi-parlo)/static_cast<double>(npar);
 side=s.shoot_range->side;
 cycle=s.shoot_range->cycle;
 s.data_store->rows=0;
 icol=0;
 xpp::Result<> film;
 if(s.shoot_range->movie==1)
   s.integrator->observer.reset_film(s);
 xpp::say_sweep_serial(s,"Range Shoot",npar+1,"each shot starts from the solution before it");
 for(i=0;i<=npar;i++)
   {
     if(xpp::job::cancelled())break;
     temp=parlo+dpar*static_cast<double>(i);
     set_val(s.parser,s.shoot_range->item,temp);
     bottom_msg(2,xpp::format("{}={:.16g}",s.shoot_range->item,temp));
     if(s.shoot_range->movie==1)
       clear_draw_window(s.session);
     
     const xpp::Result<Shot> shot=bvshoot(s,ystart,yend,s.numerics->bvp_tolerance,s.numerics->bvp_epsilon,s.numerics->bvp_max_iterates,s.model().node,0,
	     0,0,0,0.0);
     if(xpp::job::cancelled())break;
     if(!shot){ /* a value with no solution ends the sweep, naming it */
       failure=shot.error();
       failure->what=xpp::format("Range Shoot stopped at {} = {} (step {} of {}): {}",s.shoot_range->item,xpp::number(temp),i+1,npar+1,failure->what);
       break;
     }
     if(shot->end==ShootEnd::cancelled)break;
     if(s.data_store->rows==s.data_store->max_rows){
       const auto grown=stor_full(s);
       if(!grown){failure=grown.error();break;}
     }
     s.data_store->col[0][s.data_store->rows]=temp;
     if(side==SHOOT_SIDE_START)for(j=0;j<s.model().node;j++)s.data_store->col[j+1][s.data_store->rows]=ystart[j];
     else for(j=0;j<s.model().node;j++)s.data_store->col[j+1][s.data_store->rows]=yend[j];
     s.data_store->rows++;
     set_cycle(s,cycle,&icol);
     set_initial_data(s,{ystart,static_cast<size_t>(s.model().node)});
     if(const xpp::Result<> r=last_shot(s,0);!r&&!failure)failure=r.error();
     if(s.shoot_range->movie==1 && film)film=s.integrator->observer.film_clip(s);
     ping();
   }
  refresh_data(s,s.data_store->rows);
  if(report.done)report.done({});
 swap_color(s,&color,1);
 if(failure)return std::unexpected(std::move(*failure));
 if(!film)return std::unexpected(film.error());
 return s.data_store->rows;
}

namespace {

/* what a boundary-value command needs before it solves: a model it can solve for, the boundary
   conditions compiled, the storage cleared, and the options every solve runs under (the plot's
   store-from time zero while it does, put back when it ends) */
xpp::Result<> begin_shoot(xpp::AnalysisParts &s)
{
 if(s.model().nmarkov>0||s.model().compiler.nkernel>0)
   return xpp::fail("boundary_value","Can't do BVP with integral or markov eqns",xpp::command_place());

 if(s.numerics->fft||s.numerics->hist)
   return xpp::fail("boundary_value","The data table shows a Fourier or histogram result: choose Stochastic, Data to see the trajectory again before solving",xpp::command_place());
 if(s.delay->flag)
   return xpp::fail("boundary_value","Boundary value problems cannot be solved for a model with delays",xpp::command_place());
 if(auto compiled=compile_bvp(s);!compiled)return compiled;
 wipe_rep(*s.data);
 data_back(s);
 s.numerics->storflag=false;
 s.integrator->range_flag=1;
 s.numerics->poincare_map=PoincareMap::none;
 return {};
}

struct ShootStoreFrom {
 xpp::AnalysisParts &s;
 double before;
 explicit ShootStoreFrom(xpp::AnalysisParts &session) : s(session), before(session.numerics->store_from){s.numerics->store_from=0.0;}
 ~ShootStoreFrom(){s.numerics->store_from=before;}
};

/* the solution bvshoot found made the initial data and integrated and stored (the periodic solve's period
   back as it was when it found none) */
xpp::Result<> keep_shot(xpp::AnalysisParts &s, const xpp::Result<Shot> &shot, double *ystart, bool show, std::optional<std::pair<int,double>> period, const xpp::RunReport &report)
{
 xpp::FirstError problems;
 const auto restore_period=[&]{if(period)set_val(s.parser,s.model().upar_names[static_cast<std::size_t>(period->first)],period->second);};
 if(!shot){
   restore_period();
   return std::unexpected(shot.error());
 }
 problems.keep(shot->curve);
 if(shot->end==ShootEnd::update_met)
   bottom_msg(0,"No change from last point. Saving anyway");
 if(shot->end==ShootEnd::cancelled){
   restore_period();
   return problems.result();
 }
 set_initial_data(s,{ystart,static_cast<size_t>(s.model().node)});
 redraw_ics();
 if(show)
   reset_graphics(s.session);
 problems.keep(last_shot(s,1));
 s.numerics->inflag=true;
 refresh_data(s,s.data_store->rows);
 if(report.done)report.done({});
 ping();
 return problems.result();
}

} // namespace

xpp::Result<> bvp_solve(xpp::AnalysisParts &s, bool show, const xpp::RunReport &report)
{
 if(auto begun=begin_shoot(s);!begun)return begun;
 const ShootStoreFrom store_from(s);
 std::vector<double> ystart(s.model().neq),yend(s.model().neq);
 get_ic(s,1,ystart.data());
 const xpp::Result<Shot> shot=bvshoot(s,ystart.data(),yend.data(),s.numerics->bvp_tolerance,s.numerics->bvp_epsilon,s.numerics->bvp_max_iterates,s.model().node,show?1:0,
	0,0,0,0.0);
 return keep_shot(s,shot,ystart.data(),show,std::nullopt,report);
}

xpp::Result<double> bvp_solve_periodic(xpp::AnalysisParts &s, int ipar, int ivar, double sect, bool show, const xpp::RunReport &report)
{
 if(s.model().nupar==0)
   return xpp::fail("boundary_value","The model has no parameter to be the frequency",xpp::command_place());
 if(auto begun=begin_shoot(s);!begun)return std::unexpected(begun.error());
 const ShootStoreFrom store_from(s);
 std::vector<double> ystart(s.model().neq),yend(s.model().neq);
 get_ic(s,1,ystart.data());
 double oldpar;
 get_val(s.parser,s.model().upar_names[static_cast<std::size_t>(ipar)],&oldpar);
 const xpp::Result<Shot> shot=bvshoot(s,ystart.data(),yend.data(),s.numerics->bvp_tolerance,s.numerics->bvp_epsilon,s.numerics->bvp_max_iterates,s.model().node,show?1:0,
	1,ipar,ivar,sect);
 if(auto kept=keep_shot(s,shot,ystart.data(),show,std::pair{ipar,oldpar},report);!kept)return std::unexpected(kept.error());
 double period;
 get_val(s.parser,s.model().upar_names[static_cast<std::size_t>(ipar)],&period);
 return period;
}

xpp::Result<int> bvp_solve_range(xpp::AnalysisParts &s, const ShootRange *given, const xpp::RunReport &report)
{
 const ShootRange &range=given?*given:*s.shoot_range;
 if(find_user_name(s.model(),PARAMBOX,range.item)<0)return fail("boundary_value",xpp::format("No such parameter {}",range.item),command_place());
 if(auto begun=begin_shoot(s);!begun)return std::unexpected(begun.error());
 if(given)*s.shoot_range=*given;
 const ShootStoreFrom store_from(s);
 std::vector<double> ystart(s.model().neq),yend(s.model().neq);
 get_ic(s,1,ystart.data());
 return do_sh_range(s,ystart.data(),yend.data(),report);
}

xpp::Result<> last_shot(xpp::AnalysisParts &s, int flag)
{
 int i;
 double *x;
 x=&s.data_store->current[0];
 s.integrator->my_start=1;
 get_ic(s,2,x);
 s.numerics->storflag=flag;
 s.data_store->current_time=s.numerics->start_time;
 if(flag){
  s.data_store->col[0][0]=s.numerics->start_time;
  extra(s,x,s.numerics->start_time,s.model().node,s.model().neq);
  for(i=0;i<s.model().neq;i++)s.data_store->col[1+i][0]=x[i];
  s.data_store->rows=1;

}
 return integrate(s,&s.data_store->current_time,x,s.numerics->total_time,s.numerics->delta_t,1,s.numerics->store_every,&s.integrator->my_start)
   .transform([](int){});
}

xpp::Result<Shot> bvshoot(xpp::AnalysisParts &s, double *y, double *yend, double err, double eps, int maxit, int n, int ishow, int iper, int ipar, int ivar, double sect)
{
 xpp::Computation computing; /* what Escape stops (xpp_job.h) */
 xpp::FirstError shown; /* the drawn curve's failure */
 double dev,error,ytemp;

 int ntot=n;
 int i,istart=1,j;
 int info,niter=0;
 double dt=s.numerics->delta_t,t;
 double t0=s.numerics->start_time;
 double t1=s.numerics->start_time+s.numerics->total_time*dt/fabs(dt);

 if(iper)ntot=n+1;
 std::vector<int> ipvt_values(ntot);
 int *const ipvt=ipvt_values.data();
 std::vector<double> jac_v(static_cast<size_t>(ntot)*ntot);
 std::vector<double> f_v(ntot), fdev_v(ntot), y0_v(ntot), y1_v(ntot);
 double *jac=jac_v.data(), *f=f_v.data(), *fdev=fdev_v.data(), *y0=y0_v.data(), *y1=y1_v.data();
 const auto limits_place=[&]{return settings_place(s.model(),{"integration.boundary_value.max_iterates","integration.boundary_value.tolerance"});};
 /* the integration failed: its own error, at the iterate (and Jacobian column) it failed in */
 const auto integration_failed=[&](xpp::Error e,std::string_view where){
   e.what=xpp::format("Shoot: the integration failed at iterate {}{}: {}",niter,where,e.what);
   return std::unexpected(std::move(e));
 };

 for(i=0;i<n;i++)
   y0[i]=y[i];
 if(iper)  get_val(s.parser,s.model().upar_names[ipar],&y0[n]);

 while(1){
   const char esc=my_abort();
   if(esc==ESC||esc=='/')return Shot{ShootEnd::cancelled,shown.result()};

  t=t0;
 istart=1;
 if(iper)set_val(s.parser,s.model().upar_names[ipar],y0[n]);

 {
   const xpp::Result<> run=ode_int(s,y,&t,&istart,ishow);
   /* drawn as it runs, a failure only ends the curve */
   if(ishow)shown.keep(run);
   else if(!run)return integration_failed(run.error(),"");
 }
 for(i=0;i<n;i++){
   y1[i]=y[i];
 }

 do_bc(s,y0,t0,y1,t1,f,n);
 if(iper)f[n]=y1[ivar]-sect;
 error=0.0;
 for(i=0;i<ntot;i++)error+=fabs(f[i]);
 if(error<err){
   for(i=0;i<n;i++)y[i]=y0[i]; /*   Good values .... */
  if(iper){ 
    set_val(s.parser,s.model().upar_names[ipar],y0[n]);
    redraw_params();
  }
   
   for(i=0;i<n;i++)yend[i]=y1[i];
   return Shot{ShootEnd::residual_met,shown.result()};
 }
 niter++;
 if(niter>maxit) /* Too many iterates   */
   return xpp::fail("boundary_value",xpp::format("Shoot: no convergence after {} iterations: the residual of the boundary conditions {} is not below {}",
                    named_settings(s.session_parts,{"integration.boundary_value.max_iterates"}),xpp::number(error),named_settings(s.session_parts,{"integration.boundary_value.tolerance"})),limits_place());

 /*   create the Jacobian matrix ...   */
 
 for(j=0;j<ntot;j++){
   for(i=0;i<n;i++) y[i]=y0[i];
    dev=xpp::difference_step(eps,y0[j]);
   
    if(j<n) y[j]=y[j]+dev;
     ytemp=y0[j];
     y0[j]=y0[j]+dev;
  
     if(j==n)
         set_val(s.parser,s.model().upar_names[ipar],y0[j]);
       
     t=t0;
     istart=1;

      if(const xpp::Result<> run=ode_int(s,y,&t,&istart,0);!run)
        return integration_failed(run.error(),xpp::format(", perturbing {}",j<n?s.model().uvar_names[j]:s.model().upar_names[ipar]));

     do_bc(s,y0,t0,y,t1,fdev,n);
     if(iper)fdev[n]=y[ivar]-sect;
     y0[j]=ytemp;
     for(i=0;i<ntot;i++)jac[j+i*ntot]=(fdev[i]-f[i])/dev;
 }

  xpp::lu_factor(jac,ntot,ntot,ipvt,&info);
  if(info!=-1)
    return xpp::fail("boundary_value",xpp::format("Shoot: the Jacobian of the boundary conditions is singular at iterate {} (residual {})",niter,xpp::number(error)),
                     limits_place());
  for(i=0;i<ntot;i++)fdev[i]=f[i];
  xpp::lu_solve(jac,ntot,ntot,ipvt,fdev);
  error=0.0;
  for(i=0;i<ntot;i++){
    y0[i]=y0[i]-fdev[i];
    error+=fabs(fdev[i]);
  }
 
 for(i=0;i<n;i++)y[i]=y0[i];
  if(error<1.e-10){
   for(i=0;i<n;i++)yend[i]=y1[i];
    return Shot{ShootEnd::update_met,shown.result()};
  }
}
}

} // namespace xpp
