# UI review 2026-11-30: W718's comparison report as tabs

The comparison report (`paper/benchmarks/comparison/final_report.py`, its page `report_page.html`) was rebuilt from W718's
series `w718-20261129b` as eight tabs. The maintainer settled the design on 2026-11-30 in issue #1017 and Discussion #1019; this
folder keeps the pictures of the built page, one per tab at each width (390, 768 and 1280 px) in light and dark.

Decisions (from #1017, 2026-11-30):

1. The report is a tabbed page that opens on Summary; the engineering log is a tab of its own. Card W935.
2. Eight tabs in this order: Summary, Speed, Accuracy, Scaling, Continuation, Memory & cores, Method & machine, Engineering log.
   Card W935.
3. Speed: one dot chart per study, the speed-up of xppautX (other time ÷ xppautX time) on a log axis, a bar for the range over
   the repetitions, both programs' seconds in the hover and in a table, rows sorted by workload name. Card W935.
4. One rule for every tab: a chart is drawn only when it has enough to show, otherwise a table row or a sentence says so. Accuracy
   keeps the all-studies profile and the profiles of studies with at least five workloads; the other profiles are tables. Card W935.
5. Memory & cores: peak memory as a dot chart, autoX's threads as lines against ideal scaling, jobs as a table, both labelled as
   W617's run until W592 is rerun on W718's binary. Card W935.
6. Method & machine: the text is shared with the paper's section (`paper/benchmarks/method-and-machine.tex`), the machine read
   from the series' records. Card W936.

Pictures: `<tab>-<width>-<light|dark>.jpg`, the full page at each width. Each tab is one column of the page, so the pictures are
long at phone width.

Sizes and cuts: each picture is the full page at its width, JPEG quality 45. The long tabs run to 0.5-1.7 MB, above the 100-200 KB
aim: Speed, Memory & cores and Engineering log are long lists of charts and tables at every width. The capture stopped at 12000 px,
so the Speed and Memory pictures at 390 and 768 px (and the Speed picture at 1280 px) end before their last chart. Checked with a
headless Chrome run: no horizontal page scroll at any width, every chart drawn, no script error, in both schemes.
