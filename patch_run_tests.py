from pathlib import Path

p = Path("run_tests.py")
t = p.read_text(encoding="utf-8")
old, new = '["test_task6", "test_task7"]', '["test_task6", "test_task7", "test_task8"]'
if new in t:
    print("run_tests.py already includes test_task8")
elif old in t:
    p.write_text(t.replace(old, new), encoding="utf-8")
    print("run_tests.py now runs test_task8 too")
else:
    print("pattern not found: open run_tests.py and add 'test_task8' to the list of test modules by hand")