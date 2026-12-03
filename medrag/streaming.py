"""流式 HTTP 适配：传递进度、增量文本和最终结果，断开时取消生成。"""
import json
import logging
import queue
import threading

class GenerationCancelled(Exception):
    pass

def chat_events(service, question, session_id, mode):
    events = queue.Queue()
    cancelled = threading.Event()

    def emit(event):
        if cancelled.is_set():
            raise GenerationCancelled()
        events.put(event)

    def work():
        try:
            result = service.ask(question, session_id, mode, on_event=emit)
            emit(dict(type="done", result=result))
        except GenerationCancelled:
            pass
        except Exception:
            logging.exception("Streaming chat failed")
            if not cancelled.is_set():
                events.put(dict(type="error", detail="本次处理出现异常，请重试或检查服务日志。"))
        finally:
            events.put(None)

    threading.Thread(target=work, daemon=True, name="chat-stream").start()
    try:
        while True:
            try:
                event = events.get(timeout=2)
            except queue.Empty:
                event = dict(type="ping")
            if event is None:
                break
            yield json.dumps(event, ensure_ascii=False) + "\n"
    finally:
        cancelled.set()
