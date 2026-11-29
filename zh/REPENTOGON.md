# REPENTOGON：移植需要什么，以及已经做完的部分

> **状态：分析与一项实测结果。没有任何 hook 被实现。**
> 本文不改变游戏的任何行为。它记录的是：REPENTOGON 移植里最难的那个**未知**，
> 其实是已知的 —— 函数签名在本版本上的解析率是 99.2%。

`PITFALLS.md` §8.3 已经论证了 REPENTOGON 不能原样复用 —— LibZHL 的 hook 方式是
往 x86 代码里写 `jmp`，而那段代码在这里从不执行。本文回答下一个问题：如果有人
重建了 hook 后端，它需要的输入存在吗？

**大部分存在，而且是实测出来的，不是假设。**

---

## 1. 实测结果

REPENTOGON 把它的 hook 签名以 `.zhl` 文件的形式放在 `libzhl/functions/` 下 ——
共 209 个。每条是一个 x86 字节模式（允许通配符），加上它所属的 C++ 声明：

```
"558bec6aff68????????64a1????????5083ec085657a1????????33c5508d45??64a3????????8bf9897d??c707????????c747??00000000c747??00000000":
__thiscall void Entity::constructor();
```

LibZHL 在加载时拿这些模式去扫正在运行的 x86 进程。我们的 guest 镜像**就是**
同一个 x86 PE，完整映射（§8.3），所以同一个扫描可以离线跑在
`isaac-ng.exe.unpacked` 上。

`tools/zhl_scan.py` 做的就是这件事。针对 REPENTOGON **1.0.12e** 与本项目的
`isaac-ng.exe` v1.7.9b (J835)：

```
签名（全部 209 个文件）
  有效      766
  唯一匹配  760  (99.22%)
  多命中      4
  未匹配      2
  格式错误    1  （跳过）

翻译函数
  760 个 RVA 中，759 个对得上真实的 sub_ 函数（99.9%）
```

真正要紧的那条链是：签名 → RVA → 翻译函数：

```
签名             558bec6aff68????????64a1...
  唯一命中       文件偏移 0x280240
  RVA            0x00280e40
  运行时 VA      0x3c280e40
  翻译函数       sub_00280e40   ← 存在于 gen/guest_0045.c
```

翻译函数共有 15,082 个；760 个签名解析出唯一 RVA，其中 759 个落在真实函数上。

### 那 4 个多命中和 2 个未匹配是什么

不是扫描器的缺陷，而且动手前值得知道：

- **`ANM2.zhl` ×2** —— `IsPlaying` 和 `Play` 各命中两个地址，代码只差一个位移
  （`...8b4134...` 与 `...8b4154...`）。两个几乎一样的成员函数，上游给的签名
  分辨不了。靠人工比对两个候选点，或者把模式收窄。
- **`EntityPlayer.zhl` ×1** —— 同样的形态，两个候选。
- **`ReferenceCounter.zhl` ×1** —— 四个候选，其中一个远在预期区域之外
  （`0x2d93f0`）；这条签名大概太短了。
- **`Game.zhl` ×2** —— `GetCurrentRoomDesc` 与 `GetChallengeParams` 完全找不到。
  它们的模式从函数中段开始（`ffb1...`、`83b9...`）而不是 `558bec` 序言，所以
  一次重定位或内联差异就会让它们失效。原因未查明；当作「这两个要手工定位」。
- **`EntityPlayer.zhl` ×1 格式错误** —— `AnimatePickup` 的模式
  （`558BEC83E4??81EC???????535657FF`）是 **31 个十六进制字符，奇数**，最后半个
  字节悬空，原意无法还原。这是上游文件里的笔误，不是扫描失败。LibZHL 可能能容忍；
  本扫描器选择跳过，而不是去猜那个字节本该是什么。

这些都不阻塞任何事。它们是需要人工核对的那几条。

这个集合如此干净本身就有信息量：209 个文件是照着另一个构建写的，只有六条需要留意。

---

## 2. 用哪个 REPENTOGON 版本，以及为什么不需要安装包

版本分界很清楚：

```
1.0.12e                   2024-11-03   最后一个面向 Repentance 1.7.9b 的版本
1.1.0-testing-launcher-*  2024-11-03   开始面向 Repentance+
1.1.3a                    2026-11-20   当前版本；README 写的是 v1.9.7.12.J273
```

用 **1.0.12e**。更新的版本面向不同的二进制，签名对不上 —— 所以 99.22% 这个数字
是版本特定的，不能往后套。

**不需要 REPENTOGON.zip。** 它的发布包里有 `dsound.dll`、`freetype.dll`、
`libzhl.dll`、`Lua5.4.dll`、`zhlREPENTOGON.dll` —— 全是 32 位 x86 Windows 二进制，
在 arm64 进程里一个都跑不了。有用的东西是 `.zhl` 集合，它在仓库里，不需要任何
安装包：

```bash
git clone --depth 1 --branch 1.0.12e \
    https://github.com/TeamREPENTOGON/REPENTOGON.git
# 签名在 REPENTOGON/libzhl/functions/*.zhl
```

许可：REPENTOGON 是 GPL-2.0，LibZHL 是 MIT，但 `libzhl/functions` 目录作为
REPENTOGON 自有部分被排除在 MIT 之外。再分发任何由 `.zhl` 派生的东西之前，读
`libzhl/LICENSE` 和 REPENTOGON README 的 License 一节。

---

## 3. 移植实际包含什么

三个阶段，按尝试顺序。**第 1 阶段本身值得单独做，而且不需要后面两个。**

### 阶段 1 —— 让普通 Lua 模组能加载（与 REPENTOGON 无关）

这是一块独立且更小的工作，也是当前最大的缺口：从来没有 mod 在设备上加载过
（`LIMITATIONS.md` §4）。它不需要 hook 任何东西。

补丁存在（已写、离线单测通过、从未应用），但副本不在本压缩包内，所以三处修法
直接写在这里。三处都在 `source/host_android.c`。

**1. 同时只有 8 个目录句柄** —— `source/host_android.c:842`

```c
#define FIND_MAX 8          /* 改成 32 */
static DIR *g_find_dir[FIND_MAX];
```

若某个 Mod 在引擎正在枚举时自己递归子目录，就会把这个用尽并得到假的失败。

**2. 非 ASCII 名字变成 `?`** —— `u16_to_u8` / `u8_to_u16`，约 848 行

当前转换器是逐字节的，超过 0x7F 的一律放弃：

```c
dst[k++] = (w < 0x80) ? (char)w : '?';     /* 任何中文名都变成 "???" */
```

目录名含中文、重音字母或 emoji 的 Mod 一个都匹配不上。修法是真正的 UTF-8 ⇄ UTF-16
转换，含代理对，孤立代理映射到 U+FFFD，让「名字坏了」和「名字里真的有 ?」能区分。
参考补丁通过了 24 条离线断言，覆盖 ASCII、中文、Latin-1（`café`）、emoji 代理对、
孤立代理以及 `maxchars` 截断。

**3. 通配符只支持 `*` 和 `*.ext`** —— `name_matches`，约 890 行

实测：`*abc*`、`a?c`、`[ab]c` 永远不匹配。引擎自己只用那两种简单形式，所以游戏跑得
没问题 —— 但 Mod 若用更丰富的通配调用 `FindFirstFileW`，会静默地什么都拿不到。
修法是实现 Win32 语义（`*` 匹配任意长度含空，`?` 匹配恰好一个字符，按 ASCII 大小写
不敏感）。

**怎么验证：** 把一个 mod 放进 `game/mods/`，启动游戏，在日志里找加载序列。至今没有
任何一次记录的运行产生过 —— 所以这是第一个真正未知的问题，而不只是「没测过」——
它回答的正是 mod 加载路径通不通。

### 阶段 2 —— 把所有签名解析成翻译函数

纯离线分析，不改变任何东西。

```bash
python3 tools/zhl_scan.py \
    --pe isaac-ng.exe.unpacked \
    --zhl REPENTOGON/libzhl/functions \
    --gen gen \
    --tsv signatures.tsv --json signatures.json
```

每条签名输出一行：RVA、运行时 VA、`sub_XXXXXXXX`、该函数是否存在、以及声明。
这就是 hook 后端要查的表，产出只要几分钟。

在这个时候人工核对 §1 里那六条有问题的条目。

### 阶段 3 —— 造 hook 机制

这才是真正的工作量，§8.3 已经列了 LibZHL 的机制为什么不能套用。简述：

- `guest_call()` 是中心入口，但大多数调用绕过它。实测五个生成单元，直接的
  `sub_XXXXX(c)` 调用占全部调用的 **68.2% 到 99.7%**。只 hook `guest_call`
  会漏掉大部分程序。
- 所以 hook 点必须落在每个翻译函数的入口 —— 要么让 `gen_all.py` 吐一段检查
  （是对上游的 fork），要么对 192 个单元做后处理。
- ZHL 的 hook 体是 x86 汇编，必须对着 `CPU` 结构体改写成 C。

建议的第一个目标：一个没有副作用的纯 getter，用未翻译的行为对照验证。先证明
机制成立，再移植任何一个功能。

---

## 4. 材料清单

| 项 | 状态 |
|---|---|
| `isaac-ng.exe` v1.7.9b (J835)，8,650,240 字节 | **必需**；用户自备，sha256 见 `BUILD_SPEC_FOR_AGENTS.md` S1 |
| 游戏资源（`resources/packed/*.a`） | **必需**；用户自备 |
| REPENTOGON `libzhl/functions/*.zhl`，tag `1.0.12e` | 从 GitHub 取，无需安装包 |
| `tools/zhl_scan.py` | 在本压缩包内 |
| 翻译后的 `gen/` 单元 | 可重新生成（见 S2），不分发 |
| REPENTOGON.zip / Windows / Visual Studio | **不需要** |

---

## 5. 本文不声称什么

- **没有任何 hook 被实现或测试。** 99.22% 证明的是地址找得到，完全没有说明
  重写后的 hook 体行为是否一致。
- **REPENTOGON 自己新增的 Lua API 没有覆盖。** `.zhl` 描述的是对**游戏**函数的
  hook。REPENTOGON 额外向模组暴露的 API（`Isaac.*` 的增补）注册在别处 —— 很可能
  是 `libzhl/IsaacRepentance_static.cpp` 与 Lua 核心 —— 尚未考察。调用那些函数的
  模组还需要那一层。
- **99.22% 只对这一个版本对成立**（REPENTOGON 1.0.12e 对 v1.7.9b J835）。它不是
  「REPENTOGON」的普遍属性。
- **Lua 版本不同。** REPENTOGON 带的是 `Lua5.4.dll`；本项目链接的是 **Lua 5.3.3**
  （`BUILD_SPEC_FOR_AGENTS.md` S4）。任何依赖 5.4 语义或 C API 差异的 hook 都需要
  核验。

---

## 6. 给接手的人

从阶段 1 开始。它小、不需要任何 REPENTOGON 材料，而且它回答的是「mod 到底能不能
加载」—— 后面所有事情都以此为前提。如果阶段 1 失败，下游都没有意义。

然后做阶段 2，一个下午的成本，产出一张核对过的表。

然后挑**一个**函数，只对它尝试阶段 3。如果单个重写的 hook 都无法让行为一致，
那应当在铺开之前重新考虑整个方案 —— 这是一次便宜的实验，远比移植了五十个 hook
之后才发现要划算。

每一条测量都要连同产生它的命令一起记录。本文的数字可以用 `tools/zhl_scan.py`
复现，不需要别的东西。
