# 月薪喵 · 圣诞特别版（手机网页版）

把终端里的小猫动画搬到了浏览器：像素**用代码渲染成字符块**（一个字符格 = 1 像素宽 × 2 像素高，
等同终端 TrueColor 半块渲染），再加圣诞帽、飘雪、彩灯串。单个 `index.html` 自包含，
手机浏览器直接打开就能跑，也能直接把文件发给别人。

## 两个版本

| 文件 | 体积 | 内容 |
| --- | --- | --- |
| `index.html` | 约 6.4 MB | 4 只角色（月薪喵 / 马尔济斯 / 酷洛米 / 爱心喵）+ 112k 音乐 |
| `index-lite.html` | 约 3.5 MB | 3 只角色（月薪喵 / 马尔济斯 / 爱心喵）+ 96k 音乐，发文件更顺 |

**爱心喵**来自「月薪喵爱心版」（`smiling_penguin.gif`，51 帧，会举手、跳起、冒出爱心）。
它头顶飘着爱心，普通头顶检测会被爱心带偏，所以 `prep_frames.py` 里用 `fur` 模式按发色追踪头部，
圣诞帽会跟着举手动作一起移动。它的音乐和原版是同一个文件（md5 相同），无需重复内嵌。

## 怎么看

- 手机/电脑浏览器打开 `index.html` 或 `index-lite.html`（或 GitHub Pages 链接）
- 点「▶ 点击开始」——手机浏览器必须有一次点击才允许播放音乐
- 底部按钮：`换一只`（月薪喵 / 马尔济斯 / 酷洛米 / 爱心喵）、`看代码`（把渲染代码敲进终端）、`音乐 开/关`
- 双击底部那行字可显示 FPS
- 网址参数：`?c=love`、`?c=maltese`、`?c=kuromi` 指定开场角色；`?demo` 跳过开始遮罩

## 音乐为什么在手机上放不出来（已修）

旧版把 2MB 的 base64 data URL 直接赋给 `<audio src>`，在 iOS Safari 和微信内置浏览器上经常失败，
而且 iPhone 的静音键会连带静音 `<audio>`。现在的做法：

1. base64 解成字节，交给 **WebAudio** 解码播放（`decodeAudioData` + `BufferSource`）—— 不受静音键影响，循环也稳；
2. WebAudio 不可用、解码失败或解码超过 6 秒没结果时，自动退回 `<audio>` + Blob URL；
3. 失败时按钮变成「音乐 无声」并弹出提示条；切回前台会自动恢复播放。

## 圣诞元素

| 元素 | 做法 |
| --- | --- |
| 圣诞帽 | 逐帧检测头顶位置（alpha 上部区域的质心），帽子**画进像素层**，和小猫一起被渲染成字符块 |
| 飘雪 | 独立 canvas 粒子层，循环下落 |
| 彩灯串 | 终端窗口顶部的 CSS 动画灯泡 |
| 文案 | 页脚「我真的特别爱你 · 圣诞快乐」 |

## 重新构建

```bash
python tools/prep_frames.py   # GIF -> build/雪碧图 + build/meta.json（含头顶锚点）
python tools/build.py         # 模板 + 资源 -> index.html（单文件，base64 内嵌）
python tools/build.py --lite  # -> index-lite.html（只含 cat + maltese，音乐 96k）
```

依赖：Python 3.10+、Pillow；`build.py` 会用 ffmpeg 把 mp3 压到 112kbps，没有 ffmpeg 时直接用原文件。

## 资源来源

角色 GIF 与音乐来自 [Einswen/SalaryCat](https://github.com/Einswen/SalaryCat)（Apache-2.0），
本仓库沿用同一许可证，见 [LICENSE](LICENSE)。
