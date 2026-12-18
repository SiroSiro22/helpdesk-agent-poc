import argparse
import json
from pathlib import Path

from dotenv import load_dotenv

from src.agent import get_llm_client, run_helpdesk_agent

ROOT = Path(__file__).resolve().parent


def print_result(res, show_trace: bool = False) -> None:
    if show_trace:
        if res.classification is not None:
            print(f"[Intent] {res.classification.model_dump_json()}")
        for ev in res.trace:
            if ev["event"] == "tool_call":
                args_s = json.dumps(ev["args"], ensure_ascii=False)
                msg = ev["observation"].get("message") or ev["observation"].get("error")
                print(f"[Step {ev['step']}] {ev['tool']}({args_s}) -> {msg}")
            elif ev["event"] not in ("intent_classified", "final_answer"):
                print(f"[Step {ev['step']}] {ev['event']}: {ev.get('detail', '')}")
        print(
            f"[Stats] stop={res.stop_reason}, steps={res.steps_used}, "
            f"tools={res.tool_calls_used}, tokens={res.total_tokens}"
        )
    print(f"\nAgent: {res.answer}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="SiroTech Helpdesk Agent CLI")
    parser.add_argument("query", nargs="*", help="Câu hỏi cần xử lý (bỏ trống để mở chế độ chat)")
    parser.add_argument("--max-steps", type=int, default=6, help="Ngân sách bước tối đa (mặc định: 6)")
    parser.add_argument("--trace", action="store_true", help="Hiển thị phân loại ý định, tool calls và thống kê")
    parser.add_argument("--no-classify", action="store_true", help="Bỏ qua bước phân loại ý định trước khi gọi agent")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    client, model = get_llm_client()

    if args.query:
        query = " ".join(args.query).strip()
        res = run_helpdesk_agent(
            query,
            client=client,
            model=model,
            max_steps=args.max_steps,
            classify_first=not args.no_classify,
        )
        print_result(res, show_trace=args.trace)
        return

    print(f"SiroTech Helpdesk Agent ({model}) - Gõ 'exit' để thoát.\n")
    while True:
        try:
            user_input = input("Khách hàng > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nTạm biệt!")
            break
        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit", "q"}:
            print("Tạm biệt!")
            break

        res = run_helpdesk_agent(
            user_input,
            client=client,
            model=model,
            max_steps=args.max_steps,
            classify_first=not args.no_classify,
        )
        print_result(res, show_trace=args.trace)


if __name__ == "__main__":
    main()
