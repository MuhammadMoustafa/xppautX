"""W955 (#1038): one final diagram for the four program modes of the continuation workloads (W954's design, Discussion #1041).

A workload is written once, as a SPEC: its first run (an equilibrium or a map's fixed points, from the current state), the
options every branch it makes shares, and its hand runs, the continuations follow_all_branches does not make (the curves of a
period doubling, torus or fold point, the homoclinic orbit). With the option on, xppautX follows from the first run every branch
it finds (the start's second direction, the cycles of each Hopf point, both branches at each branch point). The final diagram is
those branches and the hand runs (W954 question 1); the other three programs get each branch as a run of its own, started at its
point of the run it grew from, and xppautX with the option on gets the first run and the hand runs, started at a point of the
first run's output, the jobs' included, by type and index (question 3). `unfold` makes both descriptions from the spec and the
diagram of the first run alone."""
import copy

import autoxcompare as comparison

JOB_START_TYPES = ('HB', 'BP')  # the points follow_all_branches starts a branch from (core/autox_jobs.cpp; docs/manual/09-autox.md)
SHARED_KEYS = ('mesh.intervals', 'limits.parameter_min', 'limits.parameter_max', 'limits.steps')  # widened over the cycles
STEP_KEYS = ('step.initial', 'step.max')  # the first run's, not widened: a larger maximum changes the equilibria's own points (XPPAUT labels mu26's fold a BP at 1.0, not 0.8)
FOLLOW = 'follow_all_branches'
# a run of the other programs follows its one branch: a branch point's other branches are runs of their own (with the option on the jobs
# switch at each branch point, and the count has no effect), so a switch inside a run would follow a branch twice
FOLLOW_ONE = {'max_branch_switches': 0}


def unified(d, hand=None, options=None):
    """The spec of the description `d`: its first run, the periodic runs (the cycles follow_all_branches makes: `chain`, kept for
    their names and for the starts that name them), and the hand runs (those of `hand`, by name, when given). The first run's
    options are widened so that its jobs reach where each periodic run reached (the parameter window, the mesh, and as many steps as the chain's runs together took), then `options` set. A periodic run's other options that
    differ from the first run's are an error: the jobs take the first run's, so the description says which one the workload has."""
    first, rest = d['runs'][0], d['runs'][1:]
    if first['start'].get('state') != 'current' or first['kind'] != 'equilibrium':
        raise ValueError('%s: the first run is not an equilibrium from the current state' % first['name'])
    chain = [r for r in rest if r['kind'] == 'periodic']
    wide = dict(first['autox'])
    for r in chain:
        for key in set(r['autox']) - set(SHARED_KEYS) - set(STEP_KEYS) - set(options or {}):
            if r['autox'][key] != wide.get(key):
                raise ValueError('%s: %s is %s, the first run has %s' % (r['name'], key, r['autox'][key], wide.get(key)))
        wide['mesh.intervals'] = max(wide['mesh.intervals'], r['autox']['mesh.intervals'])
        wide['limits.parameter_min'] = min(wide['limits.parameter_min'], r['autox']['limits.parameter_min'])
        wide['limits.parameter_max'] = max(wide['limits.parameter_max'], r['autox']['limits.parameter_max'])
    if chain:
        wide['limits.steps'] = max(wide['limits.steps'], sum(r['autox']['limits.steps'] for r in chain))
    wide.update(options or {})
    spec = copy.deepcopy(d)
    spec['runs'] = [dict(copy.deepcopy(first), autox=wide)] + [copy.deepcopy(r) for r in rest if r['kind'] != 'periodic' and (hand is None or r['name'] in hand)]
    spec['chain'] = [dict(name=r['name'], start=r['start']) for r in chain]
    spec['unified'] = True
    return spec


def on_description(spec):
    """The first run and the hand runs, with follow_all_branches on, as the spec's runs are (the starts in `spec` name the runs of
    the description it was made from; `unfold` has replaced them)."""
    d = {k: copy.deepcopy(v) for k, v in spec.items() if k not in ('chain', 'unified')}
    for r in d['runs']:
        r['autox'][FOLLOW] = True
    return d


class Output:
    """The diagram of the first run with its jobs: its rows by branch, the labels' rows and what a start by type and index names."""

    def __init__(self, data):
        self.rows = comparison.diagram_rows(data)
        self.spans = []  # (ibr, lo, hi) of the branches in the order the rows hold them
        for i, row in enumerate(self.rows):
            if not self.spans or self.spans[-1][0] != row['branch']:
                self.spans.append([row['branch'], i, i + 1])
            else:
                self.spans[-1][2] = i + 1
        self.by_label = {int(r['lab']): i for i, r in enumerate(self.rows) if int(r['lab']) > 0}

    def code(self, i):
        return comparison.code_of(self.rows[i]['itp']) if int(self.rows[i]['lab']) > 0 else ''

    def branch_of(self, i):
        return next(n for n, (_, lo, hi) in enumerate(self.spans) if lo <= i < hi)

    def point(self, branch, symbol, index):
        """The row of the index-th point of type `symbol` of a branch (counted from 1: autox_run's grab by type and index)."""
        _, lo, hi = self.spans[branch]
        found = [i for i in range(lo, hi) if self.code(i) == symbol]
        if len(found) < index:
            raise ValueError('branch %d has %d %s, the start names the %d-th' % (branch, len(found), symbol, index))
        return found[index - 1]

    def ordinal(self, i, lo, hi):
        """The index (from 1) of the row i among the points of its type in rows lo to hi."""
        return sum(1 for j in range(lo, i + 1) if self.code(j) == self.code(i))



def unfold(spec, data, joined):
    """(off, on, ranges) from the spec, the diagram `data` of its first run with follow_all_branches on, alone, and the `jobs` of its autox.joined event (each job's key and the branch it carries). `off` is the
    description of the other three programs: the first run, a run for each branch of the diagram (named for the periodic run of the
    spec it is, else `branch_<ibr>`), each started where it grew from, and the hand runs, their starts re-pointed. `on` is the
    description of xppautX with the option on. `ranges` are the rows of `data` of each of off's runs that the first run's jobs made,
    to read the on diagram's branches under the names of off's runs."""
    out = Output(data)
    first = spec['runs'][0]
    options = first['autox']
    chain = {r['name']: r['start'] for r in spec['chain']}
    # a job runs with ds = +step_size, or -step_size when the last element of its key is odd (core/autox_jobs.cpp: a root's key is [0] for +, [1] for -;
    # a found start's is twice its point, plus one for -): the sign each branch was run with is read from the join, not from where its parameter went
    signs = {int(j['branch']) - 1: -1 if j['key'][-1] % 2 else 1 for j in joined}
    own_key = [0 if options['step.initial'] > 0 else 1]  # the first run is the job of the start in its own direction
    own = [n for n, (ibr, _, _) in enumerate(out.spans) if any(j['key'] == own_key and int(j['branch']) - 1 == int(ibr) for j in joined)]  # the event numbers branches from 1, the diagram from 0
    if len(own) != 1:
        raise ValueError('%s: the job of key %s holds no branch of the diagram' % (first['name'], own_key))
    own = own[0]
    names, kinds = {own: first['name']}, {first['name']: first['kind']}
    off_runs, ranges = [dict(copy.deepcopy(first), autox=dict(options, **FOLLOW_ONE))], {first['name']: out.spans[own][1:]}
    for n in (n for n in range(len(out.spans)) if n != own):
        ibr, lo, hi = out.spans[n]
        origin = int(out.rows[lo]['from'])
        run = dict(autox=dict(options, **FOLLOW_ONE, **{'step.initial': signs[int(ibr)] * abs(options['step.initial'])}), parameter=first['parameter'])
        if origin == 0:
            # the start's other direction continues from the first run's first point, as a user extends a labelled point: a second
            # run from the current state would start where the first run ended in XPPAUT
            run.update(kind=first['kind'], start=dict(run=first['name'], type='EP', index=1))
        else:
            if origin not in out.by_label:
                raise ValueError('branch %s starts from label %d, which no point has' % (ibr, origin))
            p = out.by_label[origin]
            parent, symbol = out.branch_of(p), out.code(p)
            if symbol not in JOB_START_TYPES:
                raise ValueError('branch %s starts from a %s, which follow_all_branches does not start from' % (ibr, symbol))
            if parent not in names:
                raise ValueError('branch %s starts from branch %d, after it' % (ibr, parent))
            run.update(kind='periodic' if symbol == 'HB' else kinds[names[parent]],
                       start=dict(run=names[parent], type=symbol, index=out.ordinal(p, out.spans[parent][1], out.spans[parent][2])))
            if symbol == 'BP':
                run['switch'] = True
        # the periodic run of the spec that starts at this point keeps its name (a traced difference names it)
        run['name'] = names[n] = next((c for c, s in chain.items() if s == run['start'] and run['kind'] == 'periodic'), 'branch_%s' % ibr)
        if out.code(hi - 1) == 'MX':
            run['ends_unconverged'] = True  # the job ended where it did not converge, as a branch the diagram holds (autoxcompare's execute_run)
        kinds[run['name']] = run['kind']
        off_runs.append(run)
        ranges[run['name']] = (lo, hi)
    # a hand run's start names the first run or a periodic run of the spec: a point of the branch that run became
    branch_of = {name: n for n, name in names.items()}
    on_hand = []
    for r in spec['runs'][1:]:
        off, on = copy.deepcopy(r), copy.deepcopy(r)
        if 'run' in r['start']:
            b = branch_of_run(r['start']['run'], branch_of, chain)
            p = out.point(b, r['start']['type'], r['start']['index'])
            off['start'] = dict(run=names[b], type=r['start']['type'], index=out.ordinal(p, out.spans[b][1], out.spans[b][2]))
            on['start'] = dict(run=first['name'], type=r['start']['type'], index=out.ordinal(p, 0, len(out.rows)))
        off_runs.append(off)
        on_hand.append(on)
    named = {r['name'] for r in off_runs}
    off_d = {k: copy.deepcopy(v) for k, v in spec.items() if k not in ('chain', 'unified', 'runs', 'differences')}
    off_d.update(runs=off_runs, differences=[k for k in spec.get('differences', []) if k['run'] in named])
    return off_d, on_description(dict(spec, runs=[first] + on_hand)), ranges


def branch_of_run(run, branch_of, chain):
    """The branch a spec's run became: the first run's, or the one the jobs made for a periodic run; a periodic run that continues
    another from its end (a start at its EP) is that run's branch, the jobs following it to its end."""
    if run in branch_of:
        return branch_of[run]
    if chain.get(run, {}).get('type') == 'EP':
        return branch_of_run(chain[run]['run'], branch_of, chain)
    raise ValueError('no branch of the first run is the run %s' % run)
