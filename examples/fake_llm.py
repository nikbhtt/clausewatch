"""A stand-in for a real model, used to show and test the LLM fallback.

It reads the prompt on stdin and answers like a model would. With
``--lie`` it returns a quote that is not in the clause, which clausewatch
must reject.
"""
import json
import sys

prompt = sys.stdin.read()
if "Topic: renewal" in prompt and "anniversary date" in prompt:
    if "--lie" in sys.argv:
        answer = {"auto_renews": False, "quote": "This Agreement shall not renew."}
    else:
        answer = {
            "auto_renews": True,
            "non_renewal_notice_days": 45,
            "quote": "Unless cancelled, the subscription is renewed each year on the anniversary date; "
                     "cancellations must reach the Agency forty-five days ahead.",
        }
else:
    answer = {}
print(json.dumps(answer))
