import json
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from src.agent import get_llm_client, run_helpdesk_agent

ROOT = Path(__file__).resolve().parent
OUTPUT_FILE = ROOT / "runs" / "buoi1.txt"

SAMPLE_QUERIES = [
    "Kiểm tra giúp mình đơn hàng DH-2026-001 hiện đang ở trạng thái nào, mã vận đơn là gì và dự kiến khi nào giao tới?",
    "Shop cho mình hỏi bàn phím cơ Keychron K2 Pro và tai nghe Sony WH-1000XM5 hiện còn hàng không, giá bao nhiêu?",
    "Tra giúp mình các đơn hàng đặt bằng số điện thoại 0901234567, đồng thời kiểm tra chuột Logitech MX Master 3S còn hàng trong kho không?",
]


def main() -> None:
    load_dotenv(ROOT / ".env")
    client, model = get_llm_client()

    lines = [
        f"Lab Buoi 1 - Helpdesk Agent (SiroTech)",
        f"Run time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Model: {model}",
        "",
    ]

    for i, query in enumerate(SAMPLE_QUERIES, start=1):
        print(f"[{i}/{len(SAMPLE_QUERIES)}] Running query...")
        res = run_helpdesk_agent(query, client=client, model=model, max_steps=6, max_tool_calls=10)

        lines.append(f"=== Sample {i} ===")
        lines.append(f"Query: {res.query}")
        if res.classification is not None:
            lines.append(f"Intent: {res.classification.model_dump_json()}")

        lines.append("Trace:")
        for ev in res.trace:
            if ev["event"] == "tool_call":
                args_s = json.dumps(ev["args"], ensure_ascii=False)
                msg = ev["observation"].get("message") or ev["observation"].get("error")
                lines.append(f"  step {ev['step']}: {ev['tool']}({args_s}) -> {msg}")
            elif ev["event"] == "final_answer":
                lines.append(f"  step {ev['step']}: final_answer (finish_reason={ev['finish_reason']})")
            elif ev["event"] != "intent_classified":
                lines.append(f"  step {ev['step']}: {ev['event']} ({ev.get('detail', '')})")

        lines.append(
            f"Stats: stop_reason={res.stop_reason}, steps={res.steps_used}, "
            f"tool_calls={res.tool_calls_used}, tokens={res.total_tokens}"
        )
        lines.append("Answer:")
        lines.append(res.answer)
        lines.append("")

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
    print(f"Saved output to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
