# 设备测试记录 —— 2026-11-29

在一台比开发机更低端的 Android 设备上得到的实测结果。记录在这里，是因为
这些失败正是读者最可能遇到的，也因为有两条在读到日志之前被误判过。

本文件不含推断。每条都写明是从哪个文件里读出来的。

## 1. 成功的部分

自包含的 APK 在一台从未见过本项目的设备上完成解压并启动。

```
>> extracted 23790 files / 2433 MB from 5 volumes in 10s
>> guest window 0x3C000000 is occupied by 12c00000-42c00000
>> mode: child process (the guest base is taken in this process)
>> extracting child-process binary (70 MB)
>> child-process binary ready: /data/user/0/com.isaacport.launcher/files/bin/isaac
```

2.4 GB 解压用了 10 秒，比开发机还快 —— 资源是 STORED、写入路径就是普通 ext4，
这不奇怪，但足以排除内嵌资源这条路作为故障来源。

地址检测做到了它被加进来的目的。这台设备上 ART 已占用
`0x12c00000..0x42c00000`（768 MB），覆盖了 `0x3C000000` 处的 guest 窗口。
`guestBaseOccupied()` 读 `/proc/self/maps`、发现重叠，于是**第一次**启动就选了
子进程 —— 没有失败尝试、没有写 exec 开关文件、没有重启。

随后 guest 镜像在独立进程里落在了编译基址上：

```
guest: image 00400000 -> 3c000000, 154959 relocations applied, 413 IAT slots tagged
[boot] image loaded base=0x3c000000
[boot] T+   144.4 ms  PE image loaded
```

gl4es 初始化成功并报告了可用的后端：

```
[gl4es] EGL 1.4
Using GLES 2.0 backend
Hardware Full NPOT detected and used
```

注意这里是 `EGL 1.4`，而开发机上是 `EGL 1.5`。当前代码不依赖任何仅 1.5 才有的
入口点，但这是首次确认两台设备的图形栈存在差异。

## 2. 失败的部分

子进程在 7 秒后崩溃：

```
>> child exited rc=139 (★ SIGSEGV -- the game crashed) after 7s, 2675 lines
```

崩溃前最后几行是普通的 GL 操作 —— `glGenTextures`、`glBindTexture`、
`glTexParameteri`，以及一张 8x8 RGBA 纹理的 `glTexImage2D` —— 它们都没有报错。
崩溃处理器自己的报告（信号、故障地址、stage）写进了子进程的私有日志
`/data/user/0/com.isaacport.launcher/files/run-*.log`，没有 root 或 adb 读不到，
所以故障地址**未知**。

引起这次排查的低内存占用，原因就是这个崩溃，而不是加载卡住：进程已经退出，
自然不会继续持有堆内存。

## 3. 纹理数据

崩溃前的纹理转储全部是 `0xff`：

```
[texdump] 000000 ffffffff...
[texstat] 非零纹理 #1 id=1 8x8 px=4dcdb010 ret=005b0a13 ff ff ff ff
[teximg]     首 16 字节: ff ff ff ff  ff ff ff ff  ff ff ff ff  ff ff ff ff
```

不是 `0x00`，而是全 1。这和长期存在的贴图缺失问题（`LIMITATIONS.md` §3.4）
属于同一类缺陷，但填充值与那里记录的并不相同，所以这是一条新观察，不是重复。

它究竟是崩溃的原因、崩溃的后果，还是无关的第三个问题，目前没有定论。
转储出现在纹理还在创建的阶段，也就是崩溃之前。

## 4. 仍然未知的部分

- SIGSEGV 的故障地址与调用点。
- 崩溃发生在图形路径、音频路径，还是翻译后的 guest 代码里。最后成功的操作是
  GL 调用，但崩溃发生在 7 秒、2675 行日志之后，那时顺序信息已经不可靠。
- 同一份构建在开发机上强制走子进程模式时是否也会崩。这个对照能区分
  「子进程模式本身坏了」和「这台设备撞上了特定 bug」，但还没有做。

## 5. 如何补齐缺失的信息

真正关键的是子进程自己的日志，而它用文件管理器打不开。两条路：

```
adb pull /data/user/0/com.isaacport.launcher/files/run-20261129-065113.log
```

或者在已 root 的设备上把它复制到 `/sdcard/Download/`。拿到之后，崩溃处理器那
一行会给出信号、故障地址和 stage 编号，同文件里的 `probe_low4g` 输出则说明当时
的地址空间布局。

## 5a. 性能：本文档没有数据

进程在 7 秒后崩溃，而这 7 秒都在加载期，所以**没有收集到任何关于房间切换的
数据**。这台设备上那个已知的「进房间约一秒」问题因此无法从本记录判断是否改善。

`LIMITATIONS.md` §3a 记录了这个问题在别处仍未解决，以及剩下的成分是什么。
两台设备都需要一次带 `PROF=1` 的采样，才能把它从假设变成结论。

## 6. 内嵌资源路径的状态

未受影响，工作正常。本记录中没有任何内容对它有不利证据。
