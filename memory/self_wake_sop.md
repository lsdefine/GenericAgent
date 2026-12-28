持续模式：用 `code_run(inline_eval=True)` 自由编写 Python 代码，决定何时、以何种方式唤醒自己。以下仅为示例：
- 收尾时立即续一轮：`handler._done_hooks.append("检查进度，继续推进")`
- 另起任务：`parent.put_task("继续检查进度", source="delay", with_queue=False)`
- 延迟唤醒（从 `start()` 起算；若要等任务队列全部完成，再用后台线程先 `parent.task_queue.join()` 后启动计时）：
```python
from threading import Timer
Timer(3600, lambda: parent.put_task("继续检查训练进度", source="delay", with_queue=False)).start()
```
