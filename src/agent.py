import json
import os
from dataclasses import dataclass, field
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import ValidationError

from src.schemas import IntentClassification
from src.tools import TOOL_HANDLERS, TOOLS_SPEC, execute_tool

DEFAULT_BASE_URL = "https://api-fit.hcmus.edu.vn/v1"
DEFAULT_MODEL = "Qwen-27B"

SYSTEM_PROMPT = (
    "Bạn là trợ lý CSKH của cửa hàng thiết bị công nghệ SiroTech. "
    "Luôn dùng tool lookup_order khi cần tra đơn hàng và lookup_inventory khi cần tra tồn kho/giá. "
    "Chỉ trả lời dựa trên dữ liệu tool trả về, không tự bịa số liệu. "
    "Trả lời ngắn gọn, rõ ràng bằng tiếng Việt, hạn chế dùng emoji."
)


def get_llm_client() -> tuple[OpenAI, str]:
    load_dotenv()
    api_key = os.getenv("FITAI_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("Chưa cấu hình FITAI_API_KEY trong file .env")
    base_url = os.getenv("LLM_BASE_URL") or os.getenv("OPENAI_BASE_URL") or DEFAULT_BASE_URL
    model = os.getenv("LLM_MODEL") or os.getenv("MODEL_NAME") or DEFAULT_MODEL
    return OpenAI(base_url=base_url, api_key=api_key), model


def _strip_code_fence(text: str) -> str:
    s = text.strip()
    if s.startswith("```"):
        lines = s.splitlines()[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    return s


def classify_intent(
    user_text: str,
    client: OpenAI,
    model: str = DEFAULT_MODEL,
    max_retries: int = 2,
) -> IntentClassification:
    schema_json = json.dumps(IntentClassification.model_json_schema(), ensure_ascii=False)
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "Phân loại yêu cầu khách hàng của SiroTech và trích xuất order_id, phone, product_query nếu có. "
                f"Chỉ trả về JSON thuần đúng schema:\n{schema_json}"
            ),
        },
        {"role": "user", "content": user_text},
    ]

    for attempt in range(max_retries + 1):
        resp = client.chat.completions.create(model=model, messages=messages, temperature=0)
        raw = _strip_code_fence(resp.choices[0].message.content or "")
        try:
            return IntentClassification.model_validate_json(raw)
        except ValidationError as err:
            if attempt == max_retries:
                raise
            messages.append({"role": "assistant", "content": raw})
            messages.append(
                {
                    "role": "user",
                    "content": f"JSON sai schema:\n{err}\nHãy trả lại JSON thuần hợp lệ.",
                }
            )
    raise RuntimeError("Không thể phân loại ý định")


class LoopDetector:
    def __init__(
        self,
        max_same_action: int = 2,
        max_same_observation: int = 2,
        max_consecutive_errors: int = 3,
    ) -> None:
        self.max_same_action = max_same_action
        self.max_same_observation = max_same_observation
        self.max_consecutive_errors = max_consecutive_errors
        self._action_counts: dict[str, int] = {}
        self._obs_counts: dict[str, int] = {}
        self._error_streak = 0

    def check_action(self, tool_name: str, args: dict[str, Any]) -> str | None:
        sig = f"{tool_name}:{json.dumps(args, sort_keys=True, ensure_ascii=False)}"
        self._action_counts[sig] = self._action_counts.get(sig, 0) + 1
        if self._action_counts[sig] > self.max_same_action:
            return f"Lặp hành động '{sig}' quá {self.max_same_action} lần."
        return None

    def check_observation(self, tool_name: str, observation: str, is_error: bool) -> str | None:
        obs_sig = f"{tool_name}=>{observation}"
        self._obs_counts[obs_sig] = self._obs_counts.get(obs_sig, 0) + 1
        if self._obs_counts[obs_sig] > self.max_same_observation:
            return f"Tool '{tool_name}' trả về cùng kết quả quá {self.max_same_observation} lần."

        if is_error:
            self._error_streak += 1
            if self._error_streak >= self.max_consecutive_errors:
                return f"Gọi tool lỗi liên tiếp {self._error_streak} lần."
        else:
            self._error_streak = 0
        return None


@dataclass
class AgentRunResult:
    query: str
    classification: IntentClassification | None
    answer: str
    stop_reason: str
    steps_used: int
    tool_calls_used: int
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    trace: list[dict[str, Any]] = field(default_factory=list)


def _assistant_to_dict(msg: Any) -> dict[str, Any]:
    data: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
    if msg.tool_calls:
        data["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.function.name, "arguments": tc.function.arguments},
            }
            for tc in msg.tool_calls
        ]
    return data


def run_helpdesk_agent(
    user_query: str,
    client: OpenAI | None = None,
    model: str | None = None,
    *,
    max_steps: int = 6,
    max_tool_calls: int = 10,
    max_same_action: int = 2,
    max_same_observation: int = 2,
    classify_first: bool = True,
) -> AgentRunResult:
    if client is None:
        client, resolved_model = get_llm_client()
        model = model or resolved_model
    else:
        model = model or DEFAULT_MODEL

    trace: list[dict[str, Any]] = []
    classification: IntentClassification | None = None

    if classify_first:
        classification = classify_intent(user_query, client=client, model=model)
        trace.append({"step": 0, "event": "intent_classified", "data": classification.model_dump()})

    user_msg = user_query
    if classification is not None:
        user_msg = f"{user_query}\n\n[Intent]: {classification.model_dump_json()}"

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]

    detector = LoopDetector(
        max_same_action=max_same_action,
        max_same_observation=max_same_observation,
    )
    prompt_tokens = 0
    completion_tokens = 0
    tool_calls_used = 0

    for step in range(1, max_steps + 1):
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=TOOLS_SPEC,
            temperature=0,
        )
        choice = resp.choices[0]
        msg = choice.message
        usage = getattr(resp, "usage", None)
        if usage is not None:
            prompt_tokens += getattr(usage, "prompt_tokens", 0) or 0
            completion_tokens += getattr(usage, "completion_tokens", 0) or 0

        messages.append(_assistant_to_dict(msg))

        if not msg.tool_calls:
            stop_reason = "truncated_max_tokens" if choice.finish_reason == "length" else "completed"
            trace.append(
                {
                    "step": step,
                    "event": "final_answer",
                    "finish_reason": choice.finish_reason,
                    "tool_calls_requested": [],
                }
            )
            return AgentRunResult(
                query=user_query,
                classification=classification,
                answer=(msg.content or "").strip(),
                stop_reason=stop_reason,
                steps_used=step,
                tool_calls_used=tool_calls_used,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
                trace=trace,
            )

        for call in msg.tool_calls:
            tool_calls_used += 1
            if tool_calls_used > max_tool_calls:
                reason = f"Hết ngân sách gọi tool ({max_tool_calls} lượt)."
                trace.append({"step": step, "event": "tool_budget_exceeded", "detail": reason})
                return AgentRunResult(
                    query=user_query,
                    classification=classification,
                    answer=f"[DỪNG] {reason} Chuyển nhân viên hỗ trợ.",
                    stop_reason="tool_budget_exceeded",
                    steps_used=step,
                    tool_calls_used=tool_calls_used - 1,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=prompt_tokens + completion_tokens,
                    trace=trace,
                )

            fn_name = call.function.name
            raw_args = call.function.arguments or "{}"

            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                if not isinstance(parsed_args, dict):
                    raise ValueError("arguments phải là JSON object")
            except Exception as err:
                obs = json.dumps(
                    {"error": "invalid_json_arguments", "detail": str(err)},
                    ensure_ascii=False,
                )
                is_error = True
                parsed_args = {"_raw": raw_args}
            else:
                loop_reason = detector.check_action(fn_name, parsed_args)
                if loop_reason:
                    trace.append(
                        {
                            "step": step,
                            "event": "loop_detected",
                            "tool": fn_name,
                            "args": parsed_args,
                            "detail": loop_reason,
                        }
                    )
                    return AgentRunResult(
                        query=user_query,
                        classification=classification,
                        answer=f"[DỪNG DO LẶP] {loop_reason} Chuyển nhân viên hỗ trợ.",
                        stop_reason="loop_detected",
                        steps_used=step,
                        tool_calls_used=tool_calls_used,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        total_tokens=prompt_tokens + completion_tokens,
                        trace=trace,
                    )

                if fn_name not in TOOL_HANDLERS:
                    obs = json.dumps(
                        {
                            "error": "unknown_tool",
                            "allowed_tools": list(TOOL_HANDLERS.keys()),
                        },
                        ensure_ascii=False,
                    )
                    is_error = True
                else:
                    try:
                        obs = execute_tool(fn_name, parsed_args)
                        is_error = False
                    except Exception as err:
                        obs = json.dumps(
                            {"error": "tool_error", "detail": str(err)},
                            ensure_ascii=False,
                        )
                        is_error = True

            trace.append(
                {
                    "step": step,
                    "event": "tool_call",
                    "tool": fn_name,
                    "args": parsed_args,
                    "observation": json.loads(obs),
                    "is_error": is_error,
                }
            )
            messages.append({"role": "tool", "tool_call_id": call.id, "content": obs})

            post_loop = detector.check_observation(fn_name, obs, is_error=is_error)
            if post_loop:
                trace.append(
                    {
                        "step": step,
                        "event": "loop_detected",
                        "tool": fn_name,
                        "args": parsed_args,
                        "detail": post_loop,
                    }
                )
                return AgentRunResult(
                    query=user_query,
                    classification=classification,
                    answer=f"[DỪNG DO LẶP] {post_loop} Chuyển nhân viên hỗ trợ.",
                    stop_reason="loop_detected",
                    steps_used=step,
                    tool_calls_used=tool_calls_used,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=prompt_tokens + completion_tokens,
                    trace=trace,
                )

    budget_msg = f"Đã chạy đủ {max_steps} bước nhưng chưa hoàn thành."
    trace.append({"step": max_steps, "event": "step_budget_exceeded", "detail": budget_msg})
    return AgentRunResult(
        query=user_query,
        classification=classification,
        answer=f"[HẾT NGÂN SÁCH] {budget_msg} Chuyển nhân viên hỗ trợ.",
        stop_reason="step_budget_exceeded",
        steps_used=max_steps,
        tool_calls_used=tool_calls_used,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
        trace=trace,
    )
