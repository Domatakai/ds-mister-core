#!/usr/bin/env python3
"""The bench-wiring guard has to catch the shapes it exists for.

Each case below hands `check_benches.audit` a step list with something wrong
in it and requires a problem back. A guard that only ever sees a clean tree
proves nothing, which is the failure this whole file is about.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_benches
import check_readmemh
import selftest

cases = selftest.Cases()
check = cases.check


def step(name, cc, run):
    return (name, cc, run)


good = [step("tb_a", "iverilog -g2012 -o /tmp/tb_a tb/tb_a.sv rtl/a.sv",
             "vvp /tmp/tb_a"),
        step("tb_b", "iverilog -g2012 -o /tmp/tb_b tb/tb_b.sv rtl/b.sv",
             "vvp /tmp/tb_b")]

check("a fully wired pair passes",
      check_benches.audit(good, ["tb_a", "tb_b"]) == [])

# a bench in tb/ that no step compiles
check("an unrun bench is reported",
      any("tb_c" in p for p in
          check_benches.audit(good, ["tb_a", "tb_b", "tb_c"])))

# the vvp name drifting from the -o name: this is how a stale build runs
drift = [step("tb_a", "iverilog -g2012 -o /tmp/tb_a tb/tb_a.sv rtl/a.sv",
              "vvp /tmp/tb_old")]
check("a step running another binary is reported",
      any("runs /tmp/tb_old" in p
          for p in check_benches.audit(drift, ["tb_a"])))

# a compile with no run at all
norun = [step("tb_a",
              "iverilog -g2012 -o /tmp/tb_a tb/tb_a.sv rtl/a.sv", None)]
check("a compile that is never run is reported",
      any("never runs it" in p for p in check_benches.audit(norun, ["tb_a"])))

# the other direction: a source in this project's own RTL that nothing
# compiles is dead weight, and the framework folder is not asked about
tree = ["rtl/a.sv", "rtl/dead.sv", "rtl/pll.v", "sys/osd.v",
        "tb/tb_a.sv"]
check("a source no bench or build names is reported",
      check_benches.unbuilt(tree, {"rtl/a.sv", "sys/osd.v"})
      == ["rtl/dead.sv"],
      check_benches.unbuilt(tree, {"rtl/a.sv", "sys/osd.v"}))
check("a source a bench compiles is not reported",
      check_benches.unbuilt(["rtl/a.sv"], {"rtl/a.sv"}) == [], "")
check("the framework's own folder is not asked about",
      check_benches.unbuilt(["sys/gone.sv"], set()) == [], "")
check("a bench is judged by the bench rule, not this one",
      check_benches.unbuilt(["tb/tb_x.sv"], set()) == [], "")
check("IP the repository does not build is named and allowed",
      check_benches.unbuilt(["rtl/pll.v", "rtl/pll/pll_0002.v"], set()) == []
      and all(check_benches.IP.values()), check_benches.IP)
check("the IP is not in the built list, so the exception is still needed",
      not (set(check_benches.IP) & check_readmemh.built()),
      sorted(set(check_benches.IP) & check_readmemh.built()))
# the readmemh scope is a declaration, so a checker that builds a source
# must be declared too; a gap there is named rather than left silent
check("a checker naming an rtl source in no build is noted",
      check_benches.undeclared({"check_x.py": {"rtl/a.sv"}}, set())
      == ["check_x.py names rtl/a.sv, which no build holds"],
      check_benches.undeclared({"check_x.py": {"rtl/a.sv"}}, set()))
check("a source a build holds is not noted",
      check_benches.undeclared({"check_x.py": {"rtl/a.sv"}},
                               {"rtl/a.sv"}) == [], "")
check("IP is not noted as undeclared",
      check_benches.undeclared({"check_x.py": {"rtl/pll.v"}}, set()) == [],
      "")
check("a checker naming the framework's folder is not asked about",
      check_benches.undeclared({"check_x.py": {"sys/osd.v"}}, set()) == [],
      "")
# a checker that prepares a bench variant is a build too, so the bench it
# compiles has to be declared; a gap there reads as a bench nobody runs
check("a checker naming a bench no build compiles is noted",
      check_benches.undeclared({"check_x.py": {"tb/tb_x.sv"}}, set())
      == ["check_x.py names tb/tb_x.sv, which no build holds"],
      check_benches.undeclared({"check_x.py": {"tb/tb_x.sv"}}, set()))
check("a bench a step compiles is not noted",
      check_benches.undeclared({"check_x.py": {"tb/tb_a.sv"}},
                               {"tb/tb_a.sv"}) == [], "")
check("the real checkers name no rtl or tb source outside a build",
      check_benches.undeclared(check_benches.mentions(),
                               check_readmemh.built()) == [],
      check_benches.undeclared(check_benches.mentions(),
                               check_readmemh.built()))

check("the real tree has no dead rtl source",
      check_benches.unbuilt(check_readmemh.walked(),
                            check_readmemh.built()) == [],
      check_benches.unbuilt(check_readmemh.walked(),
                            check_readmemh.built()))

# and the real tree
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.exit(cases.finish("test_check_benches"))
