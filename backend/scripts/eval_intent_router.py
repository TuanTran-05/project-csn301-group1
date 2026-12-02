"""Check the chat intent router against the real model, on real conversations.

The tests script the model's answers; this asks the configured provider
(AI_PROVIDER / AI_API_KEY / AI_ROUTER_MODEL from .env) to label each message
of a few conversations and prints where it disagrees with the expected label.
Nothing is written to the database and no device is contacted.

    cd backend
    .venv/bin/python scripts/eval_intent_router.py            # VI + EN, 1 run
    .venv/bin/python scripts/eval_intent_router.py --runs 3   # VI + EN, 3 runs
    .venv/bin/python scripts/eval_intent_router.py --lang vi  # one conversation only
"""

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# A plain "python" run does not read backend/.env (Flask and the service do).
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(ENV_FILE)

from network_copilot.ai import intent  # noqa: E402  (after the environment is loaded)
from network_copilot.app import create_app  # noqa: E402

DEVICES = [{"hostname": "ROUTER-R1", "kind": "router"}, {"hostname": "SWITCH-SW1", "kind": "switch"}]

# (message, expected label, whether the assistant's previous reply was a design)
CONVERSATION_VI = [
    ("hãy xây 1 hệ thống mạng gồm 1 router, 1 switch kết nối với router và 6 pc ket noi voi switch", "design", False),
    ("đặt dải ip là 172.20.5.0/24", "design", True),
    ("thêm 1 switch nữa và nối vào router", "design", True),
    ("chạy show running config trên sw1", "read", True),
    ("chạy show ip interface r1", "read", True),
    ("kiểm tra ospf trên router", "read", False),
    ("ping từ r1 tới 8.8.8.8", "read", False),
    ("tạo vlan 10 tên SALES trên sw1", "configure", False),
    ("cấu hình ip 10.0.0.1/30 cho cổng gi0/1 của r1", "configure", False),
    ("OSPF khác gì EIGRP?", "chat", False),
    ("cảm ơn bạn", "chat", True),
    ("vẽ lại sơ đồ với 2 router chạy dự phòng", "design", True),
]

# The same conversation in English.
CONVERSATION_EN = [
    ("build a network with 1 router, 1 switch connected to the router and 6 PCs connected to the switch", "design", False),
    ("use the address range 172.20.5.0/24", "design", True),
    ("add one more switch and connect it to the router", "design", True),
    ("run show running config on sw1", "read", True),
    ("run show ip interface r1", "read", True),
    ("check ospf on the router", "read", False),
    ("ping 8.8.8.8 from r1", "read", False),
    ("create vlan 10 named SALES on sw1", "configure", False),
    ("configure ip 10.0.0.1/30 on interface gi0/1 of r1", "configure", False),
    ("what is the difference between OSPF and EIGRP?", "chat", False),
    ("thank you", "chat", True),
    ("redraw the diagram with 2 redundant routers", "design", True),
]

CONVERSATIONS = {"vi": CONVERSATION_VI, "en": CONVERSATION_EN}


def run_conversation(provider, conversation) -> int:
    """Label every message of one conversation; return the number of wrong labels."""
    wrong = 0
    history = []
    for message, expected, after_design in conversation:
        context = {"devices": DEVICES, "conversation": history[-intent.HISTORY_TURNS:],
                   "last_reply_was_design": after_design}
        try:
            raw = provider.complete(intent.ROUTER_PROMPT, message, context, schema=intent.SCHEMA)
            got = intent.extract_json_object(raw).get("intent")
        except Exception as exc:  # report and carry on
            got = f"error: {type(exc).__name__}"
        mark = "OK " if got == expected else "SAI"
        wrong += got != expected
        print(f"{mark} {expected:9} -> {got:9} | {message}")
        history += [{"role": "user", "content": message},
                    {"role": "assistant", "content": "(đề xuất sơ đồ)" if expected == "design" else "(trả lời)"}]
    return wrong


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=1, help="how many times to run each conversation")
    parser.add_argument("--lang", choices=["vi", "en", "all"], default="all")
    args = parser.parse_args()

    if not os.environ.get("AI_API_KEY"):
        print(f"AI_API_KEY is not set: add it to {ENV_FILE} (the file the NetAI service uses), "
              "or export it in this shell, then run again.", file=sys.stderr)
        return 2
    langs = ["vi", "en"] if args.lang == "all" else [args.lang]
    app = create_app()
    total = wrong = 0
    with app.app_context():
        provider = intent._provider()
        print(f"Provider {type(provider).__name__}, model "
              f"{getattr(provider, 'model', '?')}")
        for run in range(1, args.runs + 1):
            for lang in langs:
                conversation = CONVERSATIONS[lang]
                print(f"\n== Run {run}/{args.runs} · {lang.upper()} ({len(conversation)} messages)")
                bad = run_conversation(provider, conversation)
                print(f"   {len(conversation) - bad}/{len(conversation)} đúng")
                total += len(conversation)
                wrong += bad
    print(f"\nTotal: {total - wrong}/{total} đúng "
          f"({len(langs)} conversation(s) × {args.runs} run(s))")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
