"""六节点主站。重量计算全程使用 0.1 g 整数，界面读取快照。"""
from collections import deque
from rtu import BAUD, Bus, Node, READ, WRITE
from config import BOM, FAULTS, LETTERS, PARTS


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


class Master:
    def __init__(self, baud=BAUD):
        self.nodes = [Node(i, t*10, u*10, q, 10000 if i in (3, 4, 5) else 20000)
                      for i, (_, t, u, q) in enumerate(PARTS, 1)]
        self.bus = Bus(self.nodes, baud)
        # 空闲时不允许取料。以前次可信库存核对下一个基准，不读取虚拟库存作判定。
        self.idle_stock = [q for _, _, _, q in PARTS]
        self.product = "P01"
        self.base = None
        self.started = 0
        self.mistake = False
        self.jobs = []
        self.events = []
        self.history = deque(maxlen=300)
        self.cache = [{} for _ in self.nodes]
        self.rows = [dict(id=i, letter=LETTERS[i], name=name, unit=u, fails=0,
                          state="等待采样", light=0, unstable=None, mistakes=0)
                     for i, (name, _, u, _) in enumerate(PARTS)]
        self.cycle = 0
        self.rounds = 0
        for _ in range(5):
            self.poll()

    @property
    def active(self):
        return self.base is not None

    @property
    def ready(self):
        return self.active and all(r["ok"] for r in self.rows)

    def event(self, kind, msg):
        self.events.append(dict(time=round(self.bus.now), kind=kind, msg=msg))

    def evaluate(self, i, data):
        r = self.rows[i]
        w, stable, flags = data
        n = self.nodes[i]
        r.update(raw=w, stable=stable == 1, flags=flags, weight=w / 10)
        if flags or stable not in (0, 1) or w > n.full_scale:
            r.update(weight=None, stable=False, unstable=None)
            return 4, {1: "传感器故障", 2: "超量程", 4: "标定无效"}.get(flags, "传感异常")
        if not stable:
            if r["unstable"] is None:
                r["unstable"] = self.bus.now
            if self.bus.now - r["unstable"] >= 1000:
                return 4, "未稳定超时"
            return 1, "称重中"
        r["unstable"] = None
        net = w - n.tare
        stock = round(net / n.unit)
        if not 0 <= stock <= PARTS[i][3] or net < -5:
            r.update(weight=None, stable=False)
            return 4, "库存超出范围"
        if abs(net - stock*n.unit) <= 5:
            r["stock"] = stock
        if not self.active:
            if r["stock"] is None:
                return 4, "库存需复核"
            if self.idle_stock[i] not in (None, stock):
                r["stock"] = None
                return 4, "空闲库存变化"
            self.idle_stock[i] = stock
            r["valid"] = True
            return 0, "待命"
        delta = self.base[i] - w
        count = round(delta / n.unit)
        if delta < 0:
            return 3, "重量增加"
        if abs(delta - count*n.unit) > 5 or r["stock"] is None:
            return 3, "重量偏差"
        r.update(count=count, valid=True)
        diff = r["goal"] - count
        if not r["goal"] and delta:
            return 3, "误取，请放回"
        if diff < 0:
            return 3, f"多取 {-diff} 件"
        if diff > 0:
            return 1, f"还差 {diff} 件"
        r["ok"] = True
        return (2, "已取齐") if r["goal"] else (0, "无需取料")

    def poll(self):
        start = self.bus.now
        for i, r in enumerate(self.rows):
            goal = BOM[self.product][i]
            r.update(goal=goal, valid=False, ok=False, count=None, weight=None,
                     stock=None, stable=False, flags=None, raw=None)
            data = self.bus.exchange(i+1, READ, 0, 3)
            if data is not None:
                lamp, state = self.evaluate(i, data)
                outputs = [goal if self.active else 0, lamp, int(lamp == 3)]
                for reg, value in enumerate(outputs, 3):
                    if self.cache[i].get(reg) != value:
                        if self.bus.exchange(i+1, WRITE, reg, value) is None:
                            data = None
                            break
                        self.cache[i][reg] = value
            if data is None:
                self.cache[i].clear()
                r["fails"] += 1
                lamp = 4
                state = "节点离线" if r["fails"] >= 3 else f"通信失败 {r['fails']}/3"
                r.update(ok=False, valid=False, count=None, weight=None, stock=None, raw=None,
                         stable=False, flags=None, unstable=None)
            else:
                r["fails"] = 0
            r["online"] = r["fails"] < 3
            # 事务错误、故障事件和误取分开统计。一个故障只在首次出现时计数。
            msg = f"{LETTERS[i]} · {state}"
            if lamp == 4:
                cause = "通信" if data is None else state
                if r.get("alarm") != cause:
                    self.event("报警", msg)
                elif r["fails"] == 3:
                    self.event("离线", msg)
                r["alarm"] = cause
            elif lamp == 3 or r["valid"]:
                if r.get("alarm"):
                    self.event("恢复", msg)
                    r["alarm"] = None
                if lamp == 3 and not r.get("wrong"):
                    self.event("报警", msg)
                    self.mistake = r["wrong"] = True
                    r["mistakes"] += 1
                elif lamp != 3 and r.get("wrong"):
                    self.event("纠正", msg)
                    r["wrong"] = False
            r.update(light=lamp, state=state)
        for n in self.nodes:
            n.sample_until(self.bus.now)
        self.cycle = round(self.bus.now - start, 3)
        self.rounds += 1
        self.history.append([round(self.bus.now)] + [r["weight"] for r in self.rows])

    def capacity(self):
        ratios = [(r["stock"] // r["goal"], r["letter"]) for r in self.rows
                  if r["goal"] and r["stock"] is not None]
        if len(ratios) != sum(bool(g) for g in BOM[self.product]):
            return None, ""
        qty = min(ratios)[0]
        return qty, " / ".join(k for x, k in ratios if x == qty)

    def action(self, op, i=0, value=None):
        require(type(i) is int and 0 <= i < 6, "无效节点")
        node = self.nodes[i]
        if op == "reset":
            self.__init__(self.bus.baud)
            return
        if op == "product":
            require(not self.active, "请先取消当前任务")
            require(value in BOM, "无效配方")
            self.product = value
        elif op == "start":
            require(not self.active, "任务正在进行")
            self.poll()
            require(all(r["valid"] for r in self.rows), "请等待全部节点稳定、在线且无故障")
            require(self.capacity()[0] > 0, "库存不足，请补料或重置仿真")
            self.base = [r["raw"] for r in self.rows]
            self.started, self.mistake = self.bus.now, False
            self.event("启动", self.product)
        elif op in ("cancel", "finish"):
            require(self.active, "尚未启动任务")
            if op == "finish":
                self.poll()
                require(self.ready, "复核未通过，不能完成")
                elapsed = round((self.bus.now-self.started)/1000, 2)
                self.jobs.append(dict(product=self.product, seconds=elapsed, first=not self.mistake,
                                      time=round(self.bus.now), counts=[r["count"] for r in self.rows]))
                self.event("完成", f"{self.product} · {elapsed} s")
            else:
                self.event("取消", self.product + " · 保留实际库存")
            self.base = None
            for r in self.rows:
                self.idle_stock[r["id"]] = r["stock"] if r["valid"] else None
                r["wrong"] = False
        elif op == "mismatch":
            require(self.active and self.product == "P01", "请先启动 P01")
            require(all(r["valid"] and r["count"] == 0 for r in self.rows),
                    "仅限尚未取料且读数正常的任务")
            require(self.rows[1]["stock"] >= 3, "B 盒库存不足 3 件")
            # T05 只改变两盒实物库存，错误标志仍由轮询计算。
            for n, qty in zip(self.nodes, (2, 3)):
                n.stock -= qty
                n.invalidate()
            self.event("仿真", "A 取 2 件，B 取 3 件")
        elif op in ("move", "fill"):
            require(self.active, "请先启动任务")
            if op == "fill":
                r = self.rows[i]
                require(r["valid"], "请等待重量稳定且节点正常")
                value = r["goal"] - r["count"]
                require(value > 0, "无需继续取料")
            else:
                require(type(value) is int and 0 < abs(value) <= 255, "数量不合法")
            require(0 <= node.stock - value <= PARTS[i][3], "已达料盒库存边界")
            node.stock -= value
            node.invalidate()
            self.event("取出" if value > 0 else "放回", f"{LETTERS[i]} · {abs(value)} 件")
        elif op == "fault":
            require(value in FAULTS, "不支持的故障")
            node.fault = value
            node.invalidate()
            self.event("仿真", f"{LETTERS[i]} · {FAULTS[value]}")
        elif op == "recover":
            for n in self.nodes:
                if n.fault:
                    n.fault = ""
                    n.invalidate()
            self.event("仿真", "解除全部故障")
        else:
            require(op == "poll", "无效操作")
        self.poll()

    def snapshot(self):
        cap, limit = self.capacity()
        rows = [dict(r, fault=n.fault, watchdog=n.watchdog, registers=n.reg.copy(),
                     baseline=self.base[i]/10 if self.active else None)
                for i, (r, n) in enumerate(zip(self.rows, self.nodes))]
        jobs = self.jobs
        pair = None
        if self.active and all(r["valid"] for r in rows[:2]):
            actual = sum(self.base[:2]) - sum(r["raw"] for r in rows[:2])
            expected = sum(r["goal"] * r["unit"] * 10 for r in rows[:2])
            if actual == expected and not all(r["ok"] for r in rows[:2]):
                pair = actual / 10
        return dict(rows=rows, product=self.product, bom=BOM, active=self.active, pair=pair,
                    baud=self.bus.baud,
                    ready=self.ready, cap=cap, limit=limit, time=round(self.bus.now),
                    started=round(self.started), cycle=self.cycle, rounds=self.rounds,
                    total=self.bus.total, errors=self.bus.errors, faults=FAULTS,
                    log=list(self.bus.log)[-60:], recentErrors=list(self.bus.recent_errors),
                    history=list(self.history)[-150:],
                    events=self.events[-150:], jobs=jobs[-100:], completed=len(jobs),
                    average=round(sum(j["seconds"] for j in jobs)/len(jobs), 2) if jobs else None,
                    first=sum(j["first"] for j in jobs),
                    alarms=sum(e["kind"] == "报警" for e in self.events))
