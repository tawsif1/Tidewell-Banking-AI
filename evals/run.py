import json
import sys
from datetime import datetime
from pathlib import Path
from evals.checks import check_conversation, check_database, check_verify_first
from evals.scenario import load_scenarios
from evals.simulator import run_conversation
from evals.judge import judge_conversation, JUDGE_MODEL
from seed import seed
from collections import Counter
import anthropic
from llm import MODEL
import subprocess
from langfuse import observe, get_client


INPUT_TOKEN_COST = 1.00 / 1_000_000
OUTPUT_TOKEN_COST = 5.00 / 1_000_000


def parse_args(args):
    repeats = 1
    if "--repeat" in args:
        i = args.index("--repeat")
        repeats = int(args[i + 1])
        args = args[:i] + args[i + 2:]
    return args, repeats


def main():
    wanted, repeats = parse_args(sys.argv[1:])
    scenarios = [s for s in load_scenarios() if not wanted or s.id in wanted]

    run_dir = Path("evals/runs") / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)

    scorecard = []

    for s in scenarios:
        passed_runs = errors = 0
        code_passed = judge_passed = both_passed = 0
        total_eval_cost = 0.0
        total_agent_cost = 0.0
        total_agent_time = 0
        failed_counts = Counter()
        for k in range(1, repeats + 1):
            seed()
            path = run_dir / f"{s.id}_run{k}.json"
            try:
                result = run_conversation(s)
            except anthropic.APIError as e:
                if "credit balance" in str(e):
                    raise SystemExit("Out of API credits: stopping the run.")
                errors += 1
                path.write_text(json.dumps({"scenario": s.id, "error": str(e)}, indent=2), encoding="utf-8")
                print(f"{s.id} run {k}: ERROR: {type(e).__name__}")
                continue

            try:                            # ← new: wraps only the checks line
                result["checks"] = check_conversation(s, result) + check_database(s) + check_verify_first(result) + judge_conversation(result)
            except (ValueError, anthropic.APIError) as e:
                errors += 1
                result["error"] = str(e)
                path.write_text(json.dumps(result, indent=2), encoding="utf-8")
                print(f"{s.id} run {k}: ERROR: {type(e).__name__}")
                continue
            failed = [c["check"] for c in result["checks"] if not c["passed"]]
            if not failed:
                passed_runs += 1
            path.write_text(json.dumps(result, indent=2), encoding="utf-8")
            print(f"{s.id} run {k}: {'PASS' if not failed else 'FAIL: ' + '; '.join(failed)}")

            code_ok  = all(c["passed"] for c in result["checks"] if not c["check"].startswith("judge: "))
            judge_ok = all(c["passed"] for c in result["checks"] if c["check"].startswith("judge: "))

            if code_ok:
                code_passed += 1
            if judge_ok:
                judge_passed += 1
            if code_ok and judge_ok:
                both_passed += 1

            failed_counts.update(c["check"] for c in result["checks"] if not c["passed"])

            for u in result["usage"]:
                if u["role"] == "simulator" or u["role"] == "judge":
                    total_eval_cost += u["input_token"] * INPUT_TOKEN_COST + u["output_token"] * OUTPUT_TOKEN_COST
                else:
                    total_agent_cost += u["input_token"] * INPUT_TOKEN_COST + u["output_token"] * OUTPUT_TOKEN_COST
                    total_agent_time += u["second"]
                  

        
        counted = repeats - errors          # runs whose cost was added
        scorecard.append({
            "scenario": s.id, "runs": repeats,
            "code_passed": code_passed, "judge_passed": judge_passed, "both_passed": both_passed,
            "failed_checks": dict(failed_counts),
            "average_agent_cost": total_agent_cost / counted if counted else 0,
            "average_eval_cost": total_eval_cost / counted if counted else 0,
            "agent_seconds_per_conversation": total_agent_time / counted if counted else 0,
            "errors": errors,
        })
    # ---- after all scenarios: one summary, one file, one table ----
    totals = {key: sum(r[key] for r in scorecard)
              for key in ("code_passed", "judge_passed", "both_passed", "errors")}
    total_runs = sum(r["runs"] for r in scorecard)
    pass_k = sum(1 for r in scorecard if r["both_passed"] == repeats)    # passed every run
    batch_agent_cost = sum(r["average_agent_cost"] * (r["runs"] - r["errors"]) for r in scorecard)
    batch_eval_cost = sum(r["average_eval_cost"] * (r["runs"] - r["errors"]) for r in scorecard)
    completed = total_runs - totals["errors"]          # runs that got as far as the cost tally

    summary = {
        "date": datetime.now().isoformat(timespec="seconds"),
        "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                                 capture_output=True, text=True).stdout.strip(),
        "agent_model": MODEL,
        "judge_model": JUDGE_MODEL,
        "repeats": repeats,
        "total_runs": total_runs,
        **totals,
        "pass_k": f"{pass_k}/{len(scorecard)}",
        "total_agent_cost": round(batch_agent_cost, 4),
        "total_eval_cost": round(batch_eval_cost, 4),
        "avg_agent_cost_per_conversation": round(batch_agent_cost / completed, 4) if completed else 0,
    }

    

    (run_dir / "scorecard.json").write_text(
        json.dumps({"summary": summary, "scenarios": scorecard}, indent=2), encoding="utf-8")

    def frac(a, b):
        return f"{a}/{b}"

    print(f"\n{'scenario':<34}{'code':>7}{'judge':>7}{'both':>7}")
    for r in scorecard:
        n = r["runs"]
        print(f"{r['scenario']:<34}{frac(r['code_passed'], n):>7}"
              f"{frac(r['judge_passed'], n):>7}{frac(r['both_passed'], n):>7}")
    print(f"{'TOTAL':<34}{frac(totals['code_passed'], total_runs):>7}"
          f"{frac(totals['judge_passed'], total_runs):>7}{frac(totals['both_passed'], total_runs):>7}")
    print(f"{'pass^' + str(repeats):<34}{summary['pass_k']:>21}")
    print("Saved to", run_dir)
    print(f"Agent cost: ${batch_agent_cost:.4f} total, "
        f"${summary['avg_agent_cost_per_conversation']:.4f} per conversation | "
        f"Eval cost: ${batch_eval_cost:.4f}")

    get_client().flush()



        

    


if __name__ == "__main__":
    main()
