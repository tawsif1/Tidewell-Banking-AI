

import yaml
import anthropic
from dotenv import load_dotenv
from typing import Literal
from pydantic import BaseModel, Field


load_dotenv()                      # must run before the client is created
client = anthropic.Anthropic()
JUDGE_MODEL = "claude-haiku-4-5-20251001"



class Verdict(BaseModel):
    id: str = Field(
        description="the criterion id from the rubric.yaml file"
    )
    reason: str = Field(
        description="one sentence explanation of the verdict"
    )
    answer: Literal["yes", "no"] = Field(
        description="whether the conversation passed the rubric criterion"
    )

class JudgeOutput(BaseModel):
    verdicts: list[Verdict] = Field(
        description="list of verdicts for each rubric criterion"
    )

def format_transcript(result: dict) -> str:
    lines = []
    for turn in result.get("turns", []):
        lines.append(f"CUSTOMER: {turn['customer']}")             # 1. what the customer said
        for e in turn.get("tool_events", []):                     # 2. each tool, in the order it ran
            lines.append(f"  TOOL {e['name']}({e['input']}) -> {e['result']}")
        lines.append(f"AGENT: {turn['agent']}")                   # 3. what the agent replied
    return "\n".join(lines)

def judge_conversation(result: dict) -> list[dict]:
    with open("evals/rubric.yaml", encoding="utf-8") as f:
        criteria = yaml.safe_load(f)        

    transcript = format_transcript(result)
    prompt = f"""{transcript} , {criteria} , answer every criterion """

    response = client.messages.create(
    model=JUDGE_MODEL, max_tokens=1000,
    messages=[{"role": "user", "content": prompt}],
    tools=[{"name": "submit_verdicts",
            "description": "Submit one verdict per rubric criterion.",
            "input_schema": JudgeOutput.model_json_schema()}],
    tool_choice={"type": "tool", "name": "submit_verdicts"},   # must call this tool
    )
    block = next(b for b in response.content if b.type == "tool_use")
    output = JudgeOutput.model_validate(block.input) 
        # "maybe" fails here
    
    ids = ("no_invented_options", "no_info_before_verification", "grounded_facts", "cites_help_center", "clear_next_step")
    
    if len(output.verdicts) != len(ids) or any(v.id != i for v, i in zip(output.verdicts, ids)):
        raise ValueError(f"judge returned unexpected verdicts: {[v.id for v in output.verdicts]}")
    final_output = []
    for output_verdict in output.verdicts:
        
        final_output.append({
            "check": f"""judge: {output_verdict.id}""",
            "passed": output_verdict.answer == "yes",
            "detail": output_verdict.reason
        })
        

    return final_output        
        