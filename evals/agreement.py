import json
from pathlib import Path
import yaml
from evals.judge import judge_conversation
from datetime import date
import anthropic
import sys
from models import Session



IDS = ["no_invented_options", "no_info_before_verification", "grounded_facts",
       "cites_help_center", "clear_next_step"]

per_criterion = {cid: 0 for cid in IDS}

path = sys.argv[1] if len(sys.argv) > 1 else "evals/labels.yaml"  # default path if not provided as argument

with open(path, encoding="utf-8") as f:
    labels = yaml.safe_load(f)

agreed = 0
human_no = 0
caught = 0
false_alarm = 0
always_yes = 0
errors=0
disagreements = []

for label in labels:                                    # 1. one transcript at a time
    result = json.loads(Path(label["file"]).read_text(encoding="utf-8"))
    try:
        checks = judge_conversation(result)                 # a list of 5 check dicts
    except (ValueError, anthropic.APIError) as e:
        print(f"Error occurred while processing {label['file']}: {e}")
        errors += 1
        continue

    judge = {}
    reasons = {}                                           # 2. becomes {"grounded_facts": "yes", ...}
    for c in checks:
        criterion = c["check"][7:]                                # "judge: grounded_facts" -> "grounded_facts"
        judge[criterion] = "yes" if c["passed"] else "no"          # "yes" if c["passed"], else "no"
        reasons[criterion] = c["detail"]  
    for cid in IDS:                                     # 3. compare all 5
        mine = label[cid]
        if mine == "no": human_no += 1
        else:
            always_yes += 1
        theirs = judge[cid]
        if mine == theirs:
            agreed += 1                                         # count it
            per_criterion[cid] += 1
            if mine == "no":
                caught += 1
        else:
            if mine == "yes": false_alarm += 1
            disagreements.append({"file": label["file"], "criterion": cid, "mine": mine, "judge": theirs, "note": label.get("note"), "reason": reasons.get(cid)})  # save the file, cid, mine, theirs, note, reason
total = human_no + always_yes       
summary = {
"date": str(date.today()),
"agreed": agreed, "total": total,
"always_yes": always_yes,
"caught": caught, "human_no": human_no,
"false_alarms": false_alarm,
"per_criterion": per_criterion,
"disagreements": disagreements,       # the whole list, saved once
}

out_path = Path(f"evals/results/agreement_{Path(path).stem}_{date.today()}.json")
out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
print("Saved", out_path)

print(f"Agreed: {agreed}/{total}")
print(f"Per criterion: {per_criterion}")
print(f"Agreement      {agreed}/{total}")
print(f"Always-yes     {always_yes}/{total}")
print(f"Catch rate     {caught}/{human_no}")
print(f"False alarms   {false_alarm}/{always_yes}")

for d in disagreements:
    print(d, "\n")