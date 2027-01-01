# 游戏截图归档

在 GitHub 打开下表对应的文件夹，再点 **Add file → Upload files**。文件名建议写明场景或物品，同一对象的不同截图加上朝向、遮挡或序号。保留原始分辨率，避免重复压缩。上传前检查是否含有私人聊天或账号信息。

| 截图内容 | 放置目录 |
| --- | --- |
| 仓库左侧格子和页签 | [warehouse](warehouse/) |
| 启动器、扫码登录、退出确认 | [game_login](game_login/) |
| 装备属性、符石、灵饰 | [gear](gear/) |
| 天罡、地煞怪物名牌 | [tiandi](tiandi/) |
| 二十八星宿蓝色天兵 | [stars](stars/) |
| 梦魇夜叉怪物 | [yacha](yacha/) |
| 系统公告，含星宿、地煞、妖王、夜叉 | [notices](notices/) |
| 普通场景、误报对照图 | [scenes](scenes/) |
| 我的摊位、上架状态 | [stall](stall/) |
| 他人出售、求购实图 | [出售](market_regression/sell/) · [求购](market_regression/buy/) |

[market](market/) 仅存放随 Windows 软件发布的五张示例图。新增摆摊实图请放入上表的实测目录。已有摆摊实测图保留历史文件名，方便与识别报告逐张核对。

提交识别问题时，请一并说明正确名称、地点或属性。新增图片后，在对应测试中加入预期结果，参见[测试说明](../../docs/development.md)。

仓库样本保留原始尺寸，按选中页签命名。相同页码的不同内容用后缀区分。新增样本时人工核对页签、空格和堆叠数量，更新 `tests/test_warehouse_golden.py`。运行 `.venv/bin/python -m unittest tests.test_warehouse_golden` 即可离线回放，不连接游戏。
