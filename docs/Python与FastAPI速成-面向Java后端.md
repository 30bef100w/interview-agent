# Python 与 FastAPI 速成：给已经会 Java 后端的人

> 目标：能读懂并修改深问的 Python 后端代码，能独立写一个带参数校验、数据库和鉴权的 HTTP 接口。本文使用 Python 3.11+、Pydantic 2、SQLAlchemy 2 风格。预计用 2～3 天边看边练完。

## 0. 先建立一张地图

| Java 后端里熟悉的东西 | Python / FastAPI 中的对应物 | 要注意的差别 |
| --- | --- | --- |
| Java 语言 | Python | 动态类型；类型注解通常不在运行时强制执行 |
| Spring MVC Controller | FastAPI 路由函数、`APIRouter` | 路径、查询、请求体直接由函数签名描述 |
| 请求 DTO + Bean Validation | Pydantic `BaseModel`、`Field` | 创建模型时完成解析和校验 |
| `@Autowired` / 方法参数注入 | `Depends(...)` | 依赖是可调用对象；可嵌套、可覆盖 |
| JPA Entity / Repository | SQLAlchemy ORM 模型 / `Session` | `Session` 的生命周期和 `commit()` 要自己弄清楚 |
| `@ControllerAdvice` | `HTTPException` / 异常处理器 | HTTP 错误通常直接 `raise` |
| Tomcat / Spring Boot 启动器 | Uvicorn / ASGI 应用 | `uvicorn app.main:app` 的意思是导入模块中的 `app` 对象 |

把一次请求想成：**Uvicorn 接收连接 → FastAPI 匹配路由 → 解析并校验参数 → 执行依赖 → 调用业务函数 → 序列化响应**。

---

# 第一部分：读后端代码必需的 Python 语法

## 1. 变量、类型与基本运算

Python 用缩进表示代码块。通常每层 4 个空格，没有大括号，也不需要行尾分号。变量直接赋值，不写 `int x = 1` 这种声明。

```python
name = "深问"       # str：字符串；Python 没有单独的 char 类型
count = 8           # int：整数，不区分 int / long
score = 8.5         # float：浮点数
enabled = True      # bool：True / False，首字母大写
missing = None      # NoneType：类似 Java 的 null

print(type(count))  # <class 'int'>，运行时可查看实际类型
```

Python 是动态类型：变量名可以重新指向不同类型的对象。后端项目一般写**类型注解**方便阅读与检查。`name: str = "深问"` 中的 `: str` 不像 Java 字段声明那样自动阻止重新赋值；FastAPI / Pydantic 会在各自处理请求和模型的边界做运行时校验。

```python
user_id: int = 1
nickname: str | None = None       # 可以是 str 或 None
scores: list[int] = [8, 9, 7]
profile: dict[str, str] = {"role": "后端"}

user_id = "1"                    # Python 本身允许；类型检查器会提醒
```

类型转换不是隐式完成的。HTTP 查询参数本来是字符串，FastAPI 才会根据函数注解帮你解析：

```python
int("42")       # 42；非数字字符串会抛 ValueError
float("3.5")    # 3.5
str(42)         # "42"
bool(0)         # False
bool("false")   # True：非空字符串都是真，别用它解析 HTTP 布尔参数
```

常用运算：

```python
7 + 2       # 9
7 / 2       # 3.5；普通除法总得到 float
7 // 2      # 3；整除
7 % 2       # 1；取余
2 ** 3      # 8；乘方
count += 1  # 自增；Python 没有 count++
```

字符串常用写法：

```python
title = f"{name}计划 {count} 题"   # f-string，类似模板字符串
"  Redis  ".strip()               # "Redis"，去首尾空白
"Java,Python".split(",")          # ["Java", "Python"]
"redis".upper()                   # "REDIS"
"Redis".startswith("Re")          # True
"面试" in "模拟面试"              # True，检查子串
```

`str` 不可修改；`list`、`dict`、`set` 可修改。赋值通常是把名字指向对象，不会自动复制集合：

```python
a = [1, 2]
b = a
b.append(3)
print(a)       # [1, 2, 3]；a 和 b 指向同一个列表
c = a.copy()   # 浅拷贝；嵌套对象仍可能共享
```

## 2. 条件判断：`if / elif / else`

```python
score = 75

if score >= 90:
    level = "优秀"
elif score >= 60:             # Java 的 else if
    level = "合格"
else:
    level = "继续练习"

print(level)                  # 合格
```

冒号 `:` 后面开始一个缩进代码块。同一层缩进属于同一个块，缩进结束就表示块结束。Python 没有 `switch` 必须掌握的前提；复杂分支可用 `match`，但看懂 `if / elif / else` 已能读大部分后端代码。

比较和逻辑运算：

```python
age = 20
enabled = True
roles = ["admin", "user"]

age == 18       # 等于
age != 18       # 不等于
age >= 18       # 大于等于
1 <= age <= 35  # 链式比较，等价于两个条件同时成立
"admin" in roles      # 是否包含
"admin" not in roles  # 是否不包含

if age >= 18 and enabled:
    print("可以继续")
if age < 18 or not enabled:
    print("暂不可用")
```

`and`、`or`、`not` 分别对应 Java 的 `&&`、`||`、`!`，`and` / `or` 会短路求值。

**`==` 与 `is` 不一样：**`==` 比较值，`is` 比较是不是同一个对象。判断空值固定用 `is None` / `is not None`。

```python
nickname = None
if nickname is None or nickname == "":
    nickname = "匿名用户"

message = "通过" if score >= 60 else "未通过"  # 三元表达式
```

**真值规则：**`None`、`False`、`0`、`""`、`[]`、`{}`、`set()` 在条件里都算假；其他非空值通常算真。

```python
questions = []
if not questions:       # 列表为空
    print("没有题目")

question_count = None
if question_count is None:  # 只判断“没有值”，保留合法的 0
    question_count = 8
```

业务上要区分“没传”和“传了 0”时，不要只写 `if not question_count`。

## 3. 循环：`for / while / break / continue`

Python 的 `for` 直接遍历元素，不像 Java 一定从下标开始：

```python
questions = ["Redis", "MySQL", "Python"]

for question in questions:
    print(question)

for index, question in enumerate(questions):
    print(index, question)  # 同时拿下标与元素

for i in range(3):
    print(i)                # 0、1、2；不包含 3

for i in range(1, 6, 2):
    print(i)                # 1、3、5；起点、终点、步长
```

`while` 只要条件为真就重复执行。`break` 退出循环；`continue` 跳过本轮，进入下一轮。

```python
attempt = 0
while attempt < 3:
    attempt += 1
    if attempt == 1:
        continue             # 跳过第一次后面的代码
    if attempt == 3:
        break                # 直接结束循环
    print(f"第 {attempt} 次")  # 只打印第 2 次
```

字典循环默认遍历键；同时要键和值时用 `.items()`。多个列表并行遍历可以用 `zip(a, b)`，长度不同时默认以较短的列表为准。后端代码常见 `for row in rows:`、`for key, value in payload.items():`。

## 4. 列表、集合和元组

### `list`：有序、可修改，类似 `ArrayList`

```python
questions = ["Redis", "MySQL", "Java"]
questions.append("Python")            # 追加
questions.extend(["HTTP", "Docker"])  # 批量追加
questions.insert(1, "Go")          # 在指定位置插入
first = questions[0]               # 下标从 0 开始
last = questions[-1]               # 最后一个
middle = questions[1:3]           # 切片：含 1，不含 3
size = len(questions)
has_java = "Java" in questions
removed = questions.pop()          # 移除并返回最后一个
questions.remove("Go")             # 按值删除；不存在会抛 ValueError

for question in questions:
    print(question)

for index, question in enumerate(questions):
    print(index, question)
```

`questions[0]` 越界会抛 `IndexError`。`sorted(questions)` 返回排序后的新列表，`questions.sort()` 原地排序。`list` 可以装不同类型，但后端业务代码通常用 `list[str]`、`list[User]` 等注解表达预期。

### `set`：去重与快速判断，类似 `HashSet`

```python
seen: set[str] = set()
seen.add("Redis")
if "Redis" in seen:
    print("已经问过")
seen.discard("Redis")  # 不存在也不报错

a = {"Java", "Python"}
b = {"Python", "Go"}
print(a | b)         # 并集
print(a & b)         # 交集
print(a - b)         # 差集
```

### `tuple`：不可修改的序列

```python
point = (3, 5)
x, y = point                    # 解包
print(point[0])                 # 3
```

`tuple` 一旦创建不能修改元素，常用于固定结构的多个值；`(3,)` 才是单元素元组，`(3)` 只是数字 3。

常见集合推导式，先看普通循环，再看简写：

```python
roles = ["Java", "Python", "Go"]

backend_roles = []
for role in roles:
    if role != "Go":
        backend_roles.append(role)

backend_roles = [r for r in roles if r != "Go"]  # 与上面等价
unique_roles = set(roles)
```

读源码时看到 `[r for r in rows if condition]`，就按 Java Stream 的 `filter(...).toList()` 理解。

## 5. 字典 `dict`：Python 后端最常见的数据结构

字典是“键 → 值”的映射，最接近 Java 的 `Map<K, V>`。一个键只能出现一次；再次赋值会覆盖旧值。Python 的 HTTP、JSON、配置、数据库查询结果处理中都经常遇到它。

### 创建和读取

```python
session = {"id": 42, "status": "creating", "rounds": 0}
empty = {}                              # 空字典；不是空集合

print(session["id"])                   # 42；不存在会抛 KeyError
print(session.get("company"))          # None；不存在时不报错
print(session.get("company", "不限"))  # 不存在时返回默认值
print("status" in session)             # True；检查的是键，不是值
print(len(session))                     # 3；键值对数量
```

`session["id"]` 适合“这个键必须存在”；`session.get("company")` 适合可选键。`get` 的默认值只在**键不存在**时使用；键存在但值为 `None`，仍返回 `None`。

### 新增、修改、删除

```python
session["status"] = "active"          # 修改已有键
session["company"] = "字节跳动"       # 新增键
session.update({"rounds": 1, "role": "Java 后端"})  # 批量更新

removed = session.pop("company")       # 删除并返回值
session.pop("missing", None)           # 键不存在也不报错
del session["role"]                     # 键不存在会抛 KeyError

session.setdefault("rounds", 8)        # 已有 rounds，不覆盖
session.setdefault("question_count", 8)  # 不存在才写入 8
```

`update` 会覆盖重复键。`setdefault` 常用于分组统计，但表达复杂初始化逻辑时，写显式的 `if key not in d:` 往往更容易读。

### 遍历：默认是键

```python
scores = {"技术深度": 8, "项目经验": 7, "沟通表达": 9}

for key in scores:                 # 默认遍历键
    print(key, scores[key])

for key, value in scores.items(): # 同时拿键和值，最常见
    print(key, value)

for value in scores.values():     # 只遍历值
    print(value)

print(list(scores.keys()))        # 转成键的列表
```

### 嵌套字典与“字典的列表”

接口返回的 JSON 经常是多层结构，读法就是逐层取：

```python
response = {
    "session_id": 42,
    "user": {"id": 7, "name": "小明"},
    "questions": [
        {"id": 1, "topic": "Redis"},
        {"id": 2, "topic": "MySQL"},
    ],
}

print(response["user"]["name"])          # 小明
print(response["questions"][0]["topic"]) # Redis

for question in response["questions"]:
    print(question["id"], question["topic"])
```

如果中间层也可能不存在，先显式判断，或者谨慎使用 `get`：

```python
user = response.get("user")
if user is not None:
    print(user.get("name", "匿名"))
```

### 字典推导式和分组

```python
roles = ["Java", "Python", "Go"]
length_by_role = {role: len(role) for role in roles}
# {"Java": 4, "Python": 6, "Go": 2}

rows = [
    {"id": 1, "status": "finished"},
    {"id": 2, "status": "active"},
    {"id": 3, "status": "finished"},
]
grouped: dict[str, list[dict]] = {}
for row in rows:
    status = row["status"]
    grouped.setdefault(status, []).append(row)

print(grouped["finished"])  # id 为 1、3 的两条记录
```

这相当于按状态 `groupingBy`。`grouped.setdefault(status, [])` 在状态第一次出现时创建空列表，之后复用该列表。

### `dict`、JSON、Pydantic 模型的区别

| 写法 | 是什么 | 典型用途 |
| --- | --- | --- |
| `{"id": 42}` | Python `dict` 对象 | 内部临时数据、组装响应 |
| `'{"id": 42}'` | JSON 字符串 | 网络传输、文件存储 |
| `UserOut(id=42, ...)` | Pydantic 模型对象 | 明确字段、校验与序列化 |

```python
import json

data = {"id": 42, "status": "active"}
json_text = json.dumps(data, ensure_ascii=False) # dict → JSON 字符串
again = json.loads(json_text)                 # JSON 字符串 → dict
```

JSON 对象进入 Python 后通常是 `dict`，JSON 数组通常是 `list`。FastAPI 会替你处理普通请求体的 JSON 解析；路由函数拿到 Pydantic 模型时，可以用 `.model_dump()` 转为字典。数据库 ORM 对象则通过属性读取，例如 `session.id`，不能把它默认当成 `session["id"]`。

**两个常见坑：**

1. `payload.get("count") or 8` 会把合法的 `0` 也替换成 `8`；只想处理“没传”时，先检查键是否存在或结果是否为 `None`。
2. `d2 = d1` 只是共用同一个字典；要独立的浅拷贝用 `d1.copy()`。嵌套字典也要复制时，再考虑 `copy.deepcopy(d1)`。

## 6. 函数、参数和返回值

```python
def make_title(role: str, company: str = "不限") -> str:
    return f"{company} · {role}模拟面试"

make_title("Java 后端")
make_title("Java 后端", company="字节跳动")  # 关键字参数
```

`def` 定义函数，`-> str` 表示预期返回类型。Python 可以给参数默认值，调用时也可以按名字传参。`*` 后面的参数只能按名字传：

```python
def create_session(user_id: int, *, question_count: int = 8) -> dict:
    return {"user_id": user_id, "question_count": question_count}

create_session(1, question_count=10)
```

不要把可变对象直接当默认值：

```python
# 不推荐：多次调用会共享同一个列表
def add_bad(item: str, items: list[str] = []):
    items.append(item)
    return items

def add_good(item: str, items: list[str] | None = None) -> list[str]:
    if items is None:
        items = []
    items.append(item)
    return items
```

## 7. 类、异常、模块与资源管理

```python
class Interview:
    def __init__(self, session_id: int):
        self.session_id = session_id  # 实例属性

    def label(self) -> str:
        return f"面试 #{self.session_id}"
```

`self` 类似 Java 方法中的 `this`，但在定义实例方法时需要显式写出来。`@property` 可以让方法像属性一样读取；`@classmethod` 的第一个参数是类本身 `cls`。

```python
try:
    number = int("123")
except ValueError as exc:
    print(f"转换失败：{exc}")
finally:
    print("结束")

raise ValueError("题数必须为正数")
```

`import` 是导入模块。`from app.db import get_db` 表示从 `app/db.py` 里导入 `get_db`。后端一般从项目根目录启动，包的导入路径才会正确。

`with` 管理资源，类似 Java 的 try-with-resources：

```python
with open("sample.txt", encoding="utf-8") as file:
    content = file.read()
```

`yield` 会把函数变成生成器。在 FastAPI 的数据库依赖里，`yield db` 前负责创建资源，`yield` 后负责请求结束时清理资源。后文会看到真实例子。

## 8. 装饰器与异步：读接口必须认识

```python
@router.get("/users/{user_id}")
def get_user(user_id: int):
    return {"id": user_id}
```

`@router.get(...)` 是**装饰器**：在函数定义时把它注册成 HTTP 路由。理解它的用途即可，速成阶段不用自己写装饰器。

```python
async def fetch_data() -> dict:
    result = await some_async_call()
    return result
```

`async def` 定义协程函数；`await` 等待一个支持异步的操作。它适合等待网络、异步数据库等 I/O。**`async` 不是“自动多线程”**，也不会让同步阻塞代码自动变快。FastAPI 的普通 `def` 路由会在线程池中执行；`async def` 路由运行在事件循环中，里面不要直接调用耗时的同步 I/O 或长时间计算。深问的同步 SQLAlchemy `Session` 多出现在普通 `def` 路由中。

### Python 语法最小自测

能不查资料看懂下面这段，就可以进入 FastAPI：

```python
def unique_topics(rows: list[dict]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for row in rows:
        topic = str(row.get("topic") or "").strip()
        if not topic or topic in seen:
            continue
        seen.add(topic)
        result.append(topic)
    return result
```

它从字典列表中取 `topic`，去掉空白、跳过空值和重复值，保留首次出现的顺序。

---

# 第二部分：FastAPI 从一个接口到真实项目

## 9. 先理解设计思路：Spring Boot 与 FastAPI 有何不同

两者都能开发生产级 HTTP API，但默认组织方式不同。可以先用这张表建立直觉：

| 角度 | Spring Boot 常见写法 | FastAPI 常见写法 |
| --- | --- | --- |
应用如何组装 | 容器扫描组件、自动配置，注入 Bean | 显式创建 `FastAPI()`，用 `include_router()` 注册路由；普通 Python 模块直接导入 |
接口如何声明 | Controller 类 + `@GetMapping` 等注解 | 函数 + `@router.get()` 等装饰器 |
参数从哪里来 | `@PathVariable`、`@RequestParam`、`@RequestBody` 等注解 | 路径模板、函数参数类型、Pydantic 模型共同决定 |
依赖如何取得 | 常通过构造器注入长期存在的 Service Bean | `Depends` 声明每次请求要执行或复用的依赖，也可直接导入普通函数/对象 |
数据校验 | DTO + Bean Validation | Pydantic 模型与 `Field`，请求解析时校验 |
数据库事务 | 常用 `@Transactional` 声明边界 | 常显式管理 `Session`、`commit()`、`rollback()`；也可自行封装统一事务层 |
Web 执行模型 | Spring MVC 常见同步请求线程；WebFlux 另有响应式模型 | ASGI；普通 `def` 路由在线程池，`async def` 路由在事件循环 |
项目分层 | Controller / Service / Repository 是很成熟的约定 | 框架不强制目录结构；大项目同样应清晰分层 |

**不要把“FastAPI 代码短”理解成“业务逻辑都写在路由里”。** 路由负责 HTTP 边界，Service 负责业务规则，Repository 或数据访问层负责持久化，这些原则和 Java 后端相通。深问的面试引擎、题库检索、认证等复杂逻辑就在 `services/`，并非都塞进接口函数。

### 同一个“查会话”接口怎么写

Spring Boot 常见形状（示意）：

```java
@RestController
@RequestMapping("/api/interviews")
class InterviewController {
    private final InterviewService service;

    InterviewController(InterviewService service) {
        this.service = service;
    }

    @GetMapping("/{id}")
    InterviewDto get(@PathVariable long id) {
        return service.getOwnedSession(id);
    }
}
```

FastAPI 常见形状（示意，`get_owned_session` 是业务层函数）：

```python
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/interviews")

@router.get("/{session_id}", response_model=InterviewOut)
def get_interview(
    session_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return get_owned_session(db, session_id, user.id)
```

看 FastAPI 函数签名就能读到接口契约：`session_id` 来自路径，`db` 和 `user` 来自依赖，`response_model` 规定输出结构。`Depends(get_current_user)` 是**执行/解析当前请求**的依赖，不等同于把一个单例 Service 注入到 Controller 构造器。

### 一次请求如何走完

```text
Spring Boot MVC：HTTP → Filter → DispatcherServlet → Controller 参数绑定/校验
                → Service → Repository → 序列化响应

FastAPI：        HTTP → ASGI 中间件 → 路由匹配 → 参数解析/校验 + Depends 依赖
                → 路由函数 → Service/数据库 → response_model 序列化响应
```

这只是理解主流程的简图，具体项目可有额外拦截器、异常处理器、任务队列和中间件。**两边都可以写同步或异步应用**；区别在于 FastAPI 让 `def` / `async def` 的选择直接出现在路由函数上。选 `async def` 时，里面使用的数据库/HTTP 客户端也要有合适的异步 API，不能只在函数前加 `async`。

### 从 Java 迁移时最值得改的三个习惯

1. **先读函数签名。** FastAPI 的路径参数、查询参数、请求体、依赖注入都集中在签名及装饰器里。
2. **明确事务边界。** `Depends(get_db)` 只给你数据库 `Session` 并负责关闭；不会自动替每个写操作提交。不要把它直接当作 `@Transactional`。
3. **区分数据对象。** Pydantic 模型负责请求/响应，SQLAlchemy 模型负责数据库映射，普通 `dict` 负责临时映射；它们可以转换，但不能随意互换。

## 10. 最小可运行应用

新建 `main.py`：

```python
from fastapi import FastAPI

app = FastAPI(title="面试练习 API")

@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
```

安装和启动：

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install 'fastapi[standard]'
uvicorn main:app --reload
```

打开 `http://127.0.0.1:8000/health` 看 JSON；打开 `http://127.0.0.1:8000/docs` 用 Swagger UI 调接口。`main:app` 是“`main.py` 模块里的 `app` 变量”；`--reload` 只用于开发。

深问的启动对象在 [`backend/app/main.py`](../backend/app/main.py)，所以项目命令是 `uvicorn app.main:app --reload --port 8001`（在 `backend/` 目录执行）。

## 11. 路由、路径参数、查询参数、请求体

```python
from fastapi import FastAPI, Query
from pydantic import BaseModel, Field

app = FastAPI()

class CreateInterview(BaseModel):
    resume_id: int
    role: str = Field(min_length=1, max_length=80)
    question_count: int = Field(default=8, ge=1, le=20)

@app.get("/interviews/{session_id}")
def get_interview(session_id: int, detail: bool = False):
    return {"id": session_id, "detail": detail}

@app.get("/interviews")
def list_interviews(limit: int = Query(default=10, ge=1, le=100)):
    return {"limit": limit, "items": []}

@app.post("/interviews", status_code=201)
def create_interview(payload: CreateInterview):
    return {"id": 1, **payload.model_dump()}
```

对应的请求：

```text
GET  /interviews/42?detail=true       → session_id 是路径参数，detail 是查询参数
GET  /interviews?limit=20             → limit 是查询参数
POST /interviews                      → JSON 请求体映射为 CreateInterview
```

FastAPI 会根据**路径占位符、参数类型和 Pydantic 模型**推断参数来源。校验失败通常自动返回 422，响应会指出错误字段。不要在每个接口里自己重复写 `int(...)` 和字段非空检查。

## 12. Pydantic：请求 DTO、校验和响应 DTO

Pydantic 的核心是 `BaseModel`。它描述数据长什么样，并在创建模型时解析、校验。`Field` 可以写长度、范围、默认值等规则。

```python
from pydantic import BaseModel, Field

class RegisterRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=6)

class UserOut(BaseModel):
    id: int
    username: str

@app.post("/users", response_model=UserOut)
def register(payload: RegisterRequest):
    return {"id": 1, "username": payload.username, "password": payload.password}
```

此例只演示 `response_model` 的输出过滤：最终响应只包含 `id` 和 `username`。真实注册接口还必须哈希密码、处理重复用户名和数据库事务；不能把明文密码写入数据库或响应。

常用操作：

```python
payload = RegisterRequest(username="alice", password="secret123")
payload.username                    # 按属性读取
payload.model_dump()                # 转为 dict（Pydantic 2）
payload.model_dump_json()           # 转为 JSON 字符串
```

`response_model` 是响应契约：序列化并过滤返回字段，自动体现在 OpenAPI 文档中。项目里的 [`backend/app/schemas/auth.py`](../backend/app/schemas/auth.py) 定义了 `RegisterRequest`、`LoginRequest`、`UserOut` 等；[`backend/app/api/auth.py`](../backend/app/api/auth.py) 的注册接口同时使用请求模型、`response_model` 和状态码。

**区分三种“模型”：**Pydantic 模型用于 API 输入/输出；SQLAlchemy 模型映射数据库表；大模型指 LLM。它们不是一回事。

## 13. `APIRouter`：把接口分模块

真实项目不会把所有接口放在一个 `main.py`。

```python
# api/interview.py
from fastapi import APIRouter

router = APIRouter(prefix="/api/interview", tags=["interview"])

@router.get("/sessions/{session_id}")
def get_session(session_id: int):
    return {"id": session_id}
```

```python
# main.py
from fastapi import FastAPI
from api import interview

app = FastAPI()
app.include_router(interview.router)
```

最终地址是 `/api/interview/sessions/42`。深问在 [`backend/app/main.py`](../backend/app/main.py) 中集中注册各模块路由，在 [`backend/app/api/interview.py`](../backend/app/api/interview.py) 中定义面试路由。

## 14. `Depends`：FastAPI 的依赖注入

`Depends` 用于把“获取数据库连接”“解析当前用户”“校验管理员权限”等通用步骤注入接口。

```python
from fastapi import Depends, HTTPException

def get_current_user(token: str) -> dict:
    if token != "demo-token":
        raise HTTPException(status_code=401, detail="未登录")
    return {"id": 7, "name": "alice"}

@app.get("/me")
def me(user: dict = Depends(get_current_user)):
    return user
```

上面只展示依赖的形状，`token: str` 在这个示例里会被当作查询参数；**真实 Bearer Token 应从 `Authorization` 请求头读取**。深问的 [`backend/app/api/deps.py`](../backend/app/api/deps.py) 使用 `HTTPBearer`、JWT 校验和数据库查用户：

```python
@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> UserOut:
    ...
```

读这段时想成：调用 `me()` 之前，框架先执行 `get_current_user()`；如果它抛出 401，`me()` 根本不会执行。依赖可以继续依赖其他东西，例如 `get_current_user` 又依赖 `get_db`。

与 Spring 的容器注入相比，FastAPI 的依赖更贴近**每次请求的执行流程**：函数参数明确写出所需资源，便于测试时覆盖。

## 15. SQLAlchemy：读懂模型、查询和事务

### ORM 模型

```python
from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase):
    pass

class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="creating")
```

`Mapped[int]` 表示 ORM 属性的 Python 类型；`mapped_column(...)` 定义表列属性。它类似 JPA Entity 字段，但语法不同。

### `Session` 不是“面试会话”

SQLAlchemy 的 `Session` 是**数据库工作单元**，负责查询、跟踪对象变化和事务提交；深问的 `InterviewSession` 才是一条业务面试会话记录。不要把两者混淆。

```python
from sqlalchemy import select
from sqlalchemy.orm import Session

def find_session(db: Session, session_id: int) -> InterviewSession | None:
    return db.get(InterviewSession, session_id)  # 按主键取

def find_user_sessions(db: Session, user_id: int) -> list[InterviewSession]:
    stmt = select(InterviewSession).where(InterviewSession.user_id == user_id)
    return list(db.scalars(stmt).all())
```

新增与修改：

```python
session = InterviewSession(user_id=7, status="creating")
db.add(session)
db.commit()              # 真正提交事务
db.refresh(session)      # 需要数据库生成的 id 等字段时刷新

session.status = "active"
db.commit()              # 已加载对象被追踪，提交后更新
```

`db.add()` **不是**提交。出现异常需要考虑 `db.rollback()`；一个请求涉及多张表时，先确定事务边界，避免部分数据提交。深问的数据库配置与 `get_db` 在 [`backend/app/db.py`](../backend/app/db.py)，真实面试表在 [`backend/app/models/interview.py`](../backend/app/models/interview.py)。

### `yield` 依赖管理数据库生命周期

```python
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

接口写 `db: Session = Depends(get_db)`，FastAPI 为本次请求取到 `db`，请求结束后执行 `finally` 关闭它。`close()` 不等于 `commit()`；业务代码仍要明确何时提交。长时间运行的后台任务应自己创建和关闭独立 `Session`，不要把请求的 `Session` 当作永久可用对象。

## 16. 错误与响应

```python
from fastapi import HTTPException, status

@app.get("/interviews/{session_id}")
def get_interview(session_id: int):
    session = None  # 这里替换成数据库查询
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="面试会话不存在",
        )
    return session
```

常见区分：

| 状态码 | 什么时候用 |
| --- | --- |
| 400 | 请求本身合理解析了，但业务条件不满足 |
| 401 | 未登录或令牌无效 |
| 403 | 已登录但无权限 |
| 404 | 资源不存在，或不应暴露给当前用户 |
| 409 | 状态冲突，如用户名重复、会话仍在规划 |
| 422 | 请求字段格式/类型校验失败，FastAPI 通常自动返回 |
| 500 | 未预期的服务端错误，不应把敏感异常细节直接返回给用户 |

自定义响应可用 `JSONResponse`、`StreamingResponse`、`FileResponse` 等。深问的流式回答使用 `StreamingResponse`；这类接口还要考虑断线、取消、重复提交和事务一致性。

## 17. 同步、异步与后台任务

先记一条实用规则：**使用同步 SQLAlchemy、同步第三方 SDK 或文件读写的路由，优先写普通 `def`；确实调用异步 I/O 时才写 `async def` 并 `await`。**

```python
@app.get("/sync")
def sync_route():
    return blocking_database_call()  # FastAPI 在线程池执行同步路由

@app.get("/async")
async def async_route():
    return await async_network_call()  # 需要对方本身提供异步 API
```

不要写 `async def` 后直接 `time.sleep(5)`；那会阻塞事件循环。异步代码里用 `await asyncio.sleep(5)`。CPU 密集计算也不会因为加 `async` 自动变快，应考虑进程池或专门的任务系统。

FastAPI 的 `BackgroundTasks` 适合请求结束后的短小非关键任务。耗时很长、必须可重试、不能丢失的工作应设计持久化任务和恢复机制；深问的面试题单规划就需要处理进度、失败和恢复，不宜用“扔到后台就算成功”来理解。

## 18. 中间件、生命周期与配置

- **中间件**：包住整个请求/响应过程，适合请求 ID、日志、限流、CORS 等通用处理；深问在 `main.py` 中注册了 Trace 和负载告警中间件。
- **生命周期**：应用启动/关闭时执行初始化和清理；深问的 `lifespan` 做数据库结构检查与恢复任务启动。
- **配置**：用环境变量而非把密钥写死在代码里；深问的 [`backend/app/config.py`](../backend/app/config.py) 使用 `pydantic-settings` 的 `BaseSettings` 读取 `.env` 和环境变量。

开发时可以看自动生成的 `/docs`；生产环境还应注意 CORS、JWT 密钥、数据库连接池、日志中的敏感信息和反向代理配置。这些和 Java Web 的运维原则相通。

## 19. 测试一个接口

FastAPI 常用 `pytest` + `TestClient` 测 HTTP 行为：

```python
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
```

涉及数据库时，测试要用独立测试库并覆盖 `get_db` 依赖，避免碰真实数据。测试除了成功路径，还应覆盖参数错误、未登录、越权、资源不存在和事务失败。深问项目的测试位于 `backend/tests/`。

---

# 第三部分：按顺序读懂深问后端

## 20. 一条真实接口怎么读

以注册接口为例，按下面顺序看，不要一开始钻进 Agent 引擎：

1. [`backend/app/main.py`](../backend/app/main.py)：`app = FastAPI(...)` 和 `include_router(...)`，确定应用入口。
2. [`backend/app/api/auth.py`](../backend/app/api/auth.py)：`@router.post("/register", ...)`，确定 URL、请求模型、依赖、返回模型和状态码。
3. [`backend/app/schemas/auth.py`](../backend/app/schemas/auth.py)：看 `RegisterRequest`、`TokenResponse` 的字段和校验。
4. [`backend/app/api/deps.py`](../backend/app/api/deps.py)：理解当前用户是怎样从 Bearer Token 解出来的。
5. [`backend/app/db.py`](../backend/app/db.py) 与 [`backend/app/models/user.py`](../backend/app/models/user.py)：理解 `Session`、`User` 表。
6. 再看 `backend/app/services/`：密码哈希、令牌和具体业务逻辑。

再读面试主流程时，沿着 **路由 → Schema → Service → ORM 模型 → 测试** 查，不要只靠文件名猜行为。深问当前工作区有正在修改的代码；读本机文件时以实际内容为准。

## 21. 建议做的三个小练习

1. **纯 Python（30 分钟）**：实现 `unique_topics(rows)`，再写一个函数按 `status` 对面试记录分组，练 `list`、`dict`、`set`、函数与类型注解。
2. **纯 FastAPI（1～2 小时）**：写 `POST /interviews` 和 `GET /interviews/{id}`。请求体要求 `resume_id > 0`、题数 1～20；不存在返回 404。先用内存字典存数据，通过 `/docs` 调试。
3. **加数据库（2～3 小时）**：把内存字典换成 SQLite + SQLAlchemy；用 `Depends(get_db)` 注入 Session，完成查询、创建、提交，再补一条“越权访问返回 404”的测试。

完成这三个练习，再看深问的注册、面试会话、报告接口，基本就能读懂 Python Web 代码的骨架。Agent 检索、状态机、LLM 调用可以作为下一阶段的业务专题。

## 22. 一页速查

```text
list[str]         有序列表       .append(x) / [0] / [-1] / [1:3]
dict[str, int]    键值映射       d["x"] / d.get("x") / d.items()
set[str]         去重集合       .add(x) / x in seen
str | None       可空类型       用 is None 判断
def f(...)       普通函数       同步路由常用
async def f(...) 协程函数       只在异步 I/O 上 await
raise             抛异常        HTTPException 可直接终止请求
@router.get(...)  注册路由       装饰器
BaseModel         数据模型       请求校验、响应序列化
Depends(...)      依赖注入       数据库、当前用户、权限
Session           数据库工作单元 db.get / db.scalars / db.add / db.commit
yield             交出资源       依赖退出时执行 finally 清理
```

**最重要的判断：**读一个 FastAPI 函数时，先看装饰器确定 HTTP 路径，再看参数判断数据来源，接着看 `Depends` 确定前置步骤，最后看返回值和异常。这样读代码的速度会比逐行翻译 Python 语法快得多。

## 继续查官方文档

- [Python 官方中文教程](https://docs.python.org/zh-cn/3/tutorial/)：第 3～6、8、12 章。
- [FastAPI 官方中文教程](https://fastapi.tiangolo.com/zh/tutorial/)：路径参数、查询参数、请求体、响应模型、依赖注入。
- [Pydantic 文档](https://docs.pydantic.dev/latest/)：`BaseModel`、`Field`、模型序列化。
- [SQLAlchemy 2.0 ORM 快速入门](https://docs.sqlalchemy.org/en/20/orm/quickstart.html)：模型、`Session`、查询、提交。
