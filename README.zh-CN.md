# OpenDuo1 UI（中文）

[English](README.md) · **简体中文**

这是 Andy1210/OpenDuo 的 Surface Duo 1 downstream UI 仓库，包含 duo-wc、duo-shell、settings、输入策略与桌面交互改造。

> ⚠️ **实验性 alpha。** upstream OpenDuo 面向 Surface Duo 2；本仓库的 Duo 1 分支不是 upstream release，也不能把 Duo 2 硬件支持结论直接套用到 Duo 1。

## 当前 Duo 1 工作内容

- adaptive laptop input layout 与设备分类；
- virtual Input Deck、Right Alt voice-key、toolbar exit；
- App Hub、触控手势与导航行为；
- Atrium-style desktop Dock、desktop surfaces、Launcher、Calendar、Control Center；
- desktop shell 性能、内存与 input-region 修复；
- Duo 1 键盘/鼠标/输入设备分类修正。

## 截图

![Mobile Mode](docs/images/duo1/mobile-mode-dual.webp)

![Laptop Mode](docs/images/duo1/laptop-mode-dual.webp)

这些图片来自已脱敏的 Duo 1 真机验证材料，展示当前交互方向，不代表功能已经稳定完成。

## 已知限制

- compositor bottom-edge gesture zone 仍可能与 desktop Dock 冲突；
- Dock 下方仍有 cosmetic blur/highlight band；
- outside-click visual closure proof 不完整；
- manual OSK end-to-end 受 input-method 环境问题阻塞；
- 物理键盘/鼠标/Bluetooth/dock matrix 不完整；
- Waydroid 与 suspend/resume 是 kernel/system-level open issues，不是本仓库已解决问题。

## 开发边界

请继续遵守上游 `AGENTS.md` 与 `CONTRIBUTING.md` 的工程规则，尤其是设备安全、个人数据扫描、host tests 和不得虚报硬件验证状态。Duo 1 的产品行为以 OpenDuo1 主仓库与下游分支文档为准。

## License

GPL-3.0-or-later，保留 upstream OpenDuo 的 copyright 与 attribution。
