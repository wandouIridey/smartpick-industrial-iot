"""运行独立验收场景，生成可重现的仿真记录。"""
import csv
from pathlib import Path
from smartpick import Master, BOM, LETTERS
from rtu import BAUD, crc16, frame
from server import App

OUT = Path(__file__).parent / "evidence"
cases = []


def case(expected):
    def register(fn):
        cases.append((fn, expected))
        return fn
    return register


def check(cond, message):
    if not cond:
        raise AssertionError(message)


def blocked(m, op="finish", value=None):
    try:
        m.action(op, value=value)
    except ValueError:
        return
    raise AssertionError(op + " 未阻止")


def settle(m, times=None):
    if times is not None:
        for _ in range(times):
            m.poll()
        return
    # 10 Hz 采样与总线轮询独立。最多等待 0.6 s，故障标志也算确定的响应。
    deadline = m.bus.now + 600
    while m.bus.now < deadline:
        m.poll()
        if all(r["stable"] or r["flags"] for r in m.rows):
            return
    raise AssertionError("未在 600 ms 内收到稳定读数或明确的传感故障")


def fill(m, recipe=None):
    for i, x in enumerate(recipe or BOM[m.product]):
        if x:
            m.action("move", i, x)
    settle(m)


def save_csv(name, rows):
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)


def save_frames(m, name):
    if m.bus.baud != BAUD:
        return
    records = list(m.bus.log)
    save_csv(name + ".csv", [list(records[0])] + [list(x.values()) for x in records])


@case("P01 六盒绿灯，完成一次，毛重与规格相符")
def T01(m):
    m.action("start")
    check(all(n.reg[3:5] == [g, 1] for n, g in zip(m.nodes, BOM["P01"])), "初始灯态")
    fill(m)
    weights = [r["weight"] for r in m.rows]
    check(weights == [780, 830, 604, 482, 670, 870], str(weights))
    check(all(n.reg[4] == 2 for n in m.nodes) and m.ready, "灯态")
    m.action("finish")
    check(len(m.jobs) == 1 and m.jobs[0]["first"], "记录")
    save_frames(m, "normal_rtu")
    if m.bus.baud == BAUD:
        save_csv("weights.csv", [["ms", *LETTERS], *m.history])
    return f"全部绿灯，完成 1 次，毛重 {weights} g"


@case("A 少 1 件，黄灯，禁止完成")
def T02(m):
    m.action("start")
    fill(m, [3, 2, 4, 4, 2, 1])
    check(m.nodes[0].reg[4] == 1 and m.rows[0]["state"] == "还差 1 件", "少取")
    blocked(m)
    return "还差 1 件，黄灯，已拦截"


@case("多取红灯，放回恢复，保留纠正记录")
def T03(m):
    m.action("start")
    fill(m, [5, 2, 4, 4, 2, 1])
    check(m.nodes[0].reg[4:] == [3, 1], "红灯/蜂鸣器")
    blocked(m)
    m.action("move", 0, -1)
    settle(m)
    check(m.ready and m.nodes[0].reg[4:] == [2, 0], "恢复")
    m.action("finish")
    check(not m.jobs[0]["first"] and any(e["kind"] == "纠正" for e in m.events), "纠正")
    return "多取 1 件红灯，纠正后绿灯，首次正确率 0%"


@case("P03 误取零目标 B，A 未满足")
def T04(m):
    m.action("product", value="P03")
    m.action("start")
    m.action("move", 1, 1)
    settle(m)
    check(m.rows[0]["light"] == 1 and m.rows[1]["light"] == 3, "误取")
    blocked(m)
    return "A 黄灯，B 红灯，已拦截"


@case("A+B 共减 40 g，分盒检查拦截错配")
def T05(m):
    m.action("start")
    m.action("mismatch")
    settle(m)
    check(m.snapshot()["pair"] == 40, "错配展示")
    fill(m, [0, 0, 4, 4, 2, 1])
    check(sum(m.base[:2])-sum(r["raw"] for r in m.rows[:2]) == 400, "总重")
    check([r["light"] for r in m.rows[:2]] == [1, 3], "分盒")
    blocked(m)
    return "40 g，A 少 2，B 多 1，已拦截"


@case("手压期间无有效计数，稳定后恢复")
def T06(m):
    m.action("start")
    fill(m)
    t = m.bus.now
    m.action("fault", 0, "shake")
    check(not m.ready and m.rows[0]["count"] is None, "误完成")
    blocked(m)
    while m.bus.now - t < 2000 and m.rows[0]["light"] != 4:
        m.poll()
    delay = m.bus.now-t
    check(m.rows[0]["light"] == 4 and delay <= 2000, "超时报警")
    m.action("recover")
    settle(m)
    check(m.ready, "恢复")
    return f"波动锁定，{delay:.1f} ms 橙色报警，稳定后可完成"


@case("三类故障位均使重量无效，恢复后可完成")
def T07(m):
    m.action("start")
    fill(m)
    for f, flag in [("sensor", 1), ("range", 2), ("cal", 4)]:
        m.action("fault", 2, f)
        settle(m)
        r = m.rows[2]
        check(r["weight"] is None and r["light"] == 4 and r["flags"] == flag, f)
        blocked(m)
    m.action("recover")
    settle(m)
    check(m.ready, "恢复")
    return "故障位 1/2/4 均橙色，重量无效，已恢复"


@case("连续三轮失败判离线，看门狗动作，恢复保留基准")
def T08(m):
    m.action("start")
    fill(m)
    m.action("fault", 0, "offline")
    check(not m.ready and m.rows[0]["online"], "首轮失败")
    m.poll()
    check(m.rows[0]["online"], "提前离线")
    m.poll()
    check(not m.rows[0]["online"] and m.bus.errors == 6, "离线或重试")
    blocked(m)
    m.action("move", 0, 1)
    settle(m, 7)
    check(m.nodes[0].watchdog and m.nodes[0].reg[4] == 4, "看门狗")
    m.action("recover")
    settle(m)
    check(m.rows[0]["count"] == 5 and m.base[0] == 8000, "基准变化")
    blocked(m)
    m.action("move", 0, -1)
    settle(m)
    check(m.ready, "未解锁")
    return "6 次超时后离线，橙闪，恢复仍按 800 g 判多取，放回解锁"


@case("CRC 错误、丢帧和非法地址重试后阻止完成")
def T09(m):
    m.action("start")
    fill(m)
    for fault, msg in [("crc", "CRC 错误"), ("lost", "应答超时"), ("address", "异常码 02")]:
        m.action("fault", 5, fault)
        settle(m, 2)
        check(not m.rows[5]["online"] and m.rows[5]["weight"] is None, fault)
        check(m.bus.log[-1]["attempt"] == 2 and m.bus.log[-1]["error"] == msg, msg)
        blocked(m)
        m.action("recover")
        settle(m)
        check(m.ready, "恢复")
    save_frames(m, "fault_rtu")
    return "三类错误均重试一次，连续三轮判离线，错误数据未参与计算"


@case("未完成任务禁止切换，取消保留库存，下次重新取基准")
def T10(m):
    m.action("start")
    m.action("move", 0, 1)
    settle(m)
    blocked(m, "product", "P02")
    m.action("cancel")
    m.action("product", value="P02")
    m.action("start")
    check(m.base[0] == 7950 and m.nodes[0].reg[3] == 2, "旧基准或配方")
    return "切换已拦截，取消后 P02 基准 795 g，A 目标 2"


@case("P01 初始 15 件，E 限制，取齐后 14 件")
def T11(m):
    check(m.capacity() == (15, "E"), "初始预测")
    m.action("start")
    fill(m)
    check(m.capacity() == (14, "E"), "余量预测")
    return "E 盒为瓶颈，15 → 14 件"


@case("协议回归，非法写拒绝，重复写幂等")
def R01(m):
    n = m.nodes[0]
    def send(hexstr):
        return n.reply(frame(bytes.fromhex(hexstr)), m.bus.now)
    check(crc16(b"123456789") == 0x4b37, "CRC")
    check(send("01 03 00 00 00 01") == bytes.fromhex("01 03 02 1F 40 B1 84"), "重量")
    check(send("01 06 00 00 00 01")[2] == 2, "只读")
    check(send("01 06 00 04 00 05")[2] == 3, "灯值越界")
    check(send("01 06 00 04 00 02") == send("01 06 00 04 00 02") and n.reg[4] == 2, "幂等")
    return "阶段 1 应答一致，异常码 02/03，重复写入后为绿灯"


@case("正常一轮 ≤300 ms，多取报警 ≤2000 ms，记录启动写入")
def R02(m):
    cycle = m.cycle
    m.action("start")
    start = m.cycle
    t = m.bus.now
    m.action("move", 5, 2)
    while m.bus.now-t < 2000 and m.rows[5]["light"] != 3:
        m.poll()
    delay = m.bus.now-t
    check(cycle <= 300 and delay <= 2000 and m.rows[5]["light"] == 3, "时限")
    check(cycle == 1560000 / m.bus.baud and start == 4320000 / m.bus.baud, "帧长计时")
    return f"仿真时钟，常规 {cycle} ms，启动 {start} ms，多取报警 {delay:.1f} ms"


@case("允差边界、偏差超限和重量增加")
def R03(m):
    m.action("start")
    fill(m)
    n = m.nodes[0]
    for offset, expected in [(5, True), (6, False), (201, False)]:
        n.offset = offset
        settle(m, 4)
        check(m.ready == expected, str(offset))
    return "偏差 0.5 g 允许，0.6 g 和超基准增重均拦截"


@case("满载多出 5 g 或空闲无故缺件均不得建立基准")
def R04(m):
    for offset in (50, -50):
        m.nodes[0].offset = offset
        settle(m, 5)
        blocked(m, "start")
        check(m.capacity()[0] is None and not m.active, "异常基准")
    m.nodes[0].offset = 0
    settle(m, 5)
    m.action("start")
    fill(m, [3, 2, 4, 4, 2, 1])
    blocked(m)
    return "正负一件偏差均锁定，恢复后实际取 3 件仍差 1 件"


@case("取齐指令连发、稳定后重发均不重复扣料")
def R05(m):
    m.action("start")
    m.action("fill", 0)
    blocked(m, "fill")
    settle(m)
    blocked(m, "fill")
    check(m.rows[0]["count"] == 4 and m.nodes[0].stock == 96, "重复扣料")
    return "三次提交只取 4 件，余 96 件"


@case("持续断线只计一次报警，恢复后新的断线重新计数")
def R06(m):
    for count in (1, 2):
        m.action("fault", 0, "offline")
        settle(m, 3)
        check(m.snapshot()["alarms"] == count, "同次断线重复计数")
        m.action("recover")
        settle(m)
    check(m.bus.errors == 16, "重试明细丢失")
    return "两次断线、两次报警，保留 16 次超时"


@case("CRC 正确的残缺异常帧和非法稳定标志不能放行")
def R07(m):
    m.action("start")
    fill(m)
    node = m.nodes[0]
    reply = node.reply
    def malformed(packet, now):
        return frame(bytes.fromhex("01 83"))
    node.reply = malformed
    m.poll()
    check(not m.ready and m.bus.errors == 2, "异常帧")
    def wrong_flag(packet, now):
        res = reply(packet, now)
        return frame(res[:5]+bytes([0, 2])+res[7:-2]) if packet[1] == 3 else res
    node.reply = wrong_flag
    m.poll()
    check(not m.ready and not m.rows[0]["valid"], "非法稳定标志")
    node.reply = reply
    m.poll()
    check(m.ready, "恢复")
    return "异常帧已重试，无效标志被拒收，主站持续运行"


@case("超过传感器量程或 16 位容量时设置故障位，不崩溃")
def R08(m):
    for offset in (14000, 70000, -10000):
        m.nodes[0].offset = offset
        settle(m, 5)
        check(m.rows[0]["flags"] & 2 and m.rows[0]["weight"] is None, "越界截断")
        blocked(m, "start")
    return "超量程、溢出、负毛重均标为无效"


@case("旧页面的取消命令不能取消另一窗口新启动的任务")
def R09(m):
    app = App(8765, m.bus.baud)
    def command(name):
        return dict(op=name, task=app.task, session=app.session)
    app.apply(command("start"))
    old = command("cancel")
    app.apply(old)
    app.apply(command("start"))
    try:
        app.apply(old)
    except ValueError:
        check(app.master.active, "新任务被错误取消")
        return "旧指令被拒绝，新任务仍在运行"
    raise AssertionError("过期指令被接受")


@case("三种配方连续生产至首个库存瓶颈，耗尽后禁止启动")
def R10(m):
    for product, qty, limit in [("P01", 15, "E"), ("P02", 10, "F"), ("P03", 13, "C")]:
        m.action("reset")
        m.action("product", value=product)
        for left in range(qty, 0, -1):
            check(m.capacity()[0] == left, "库存预测变化错误")
            m.action("start")
            for i, goal in enumerate(BOM[product]):
                if goal:
                    m.action("fill", i)
            settle(m)
            m.action("finish")
        check(len(m.jobs) == qty and m.capacity() == (0, limit), "连续生产记录")
        blocked(m, "start")
    return "分别完成 15、10、13 件，E、F、C 依次限制，各自耗尽后均拦截"


@case("读寄存器不能代替采样，第三个新样本产生前禁止完成")
def R11(m):
    m.action("start")
    fill(m, [3, 2, 4, 4, 2, 1])
    node = m.nodes[0]
    before = node.tick
    m.action("move", 0, 1)
    check(not m.ready and m.rows[0]["count"] is None, "动作后沿用旧值")
    deadline = m.bus.now + 600
    while not m.ready and m.bus.now < deadline:
        m.poll()
        if node.tick - before < 3:
            check(not m.ready, "样本不足放行")
    check(m.ready and len(node.samples) == 3, "稳定后仍未通过")
    return "动作立即锁定，三次采样并经主站读取后解锁"


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    rows = [["编号", "波特率", "预期", "仿真实际", "结论"]]
    for baud in (19200, 9600):
        for fn, expected in cases:
            try:
                actual, result = fn(Master(baud)), "通过"
            except Exception as ex:
                actual, result = repr(ex), "失败"
            rows.append([fn.__name__, baud, expected, actual, result])
            print(baud, fn.__name__, result, actual)
    save_csv("acceptance.csv", rows)
    raise SystemExit(int(any(row[-1] == "失败" for row in rows)))
