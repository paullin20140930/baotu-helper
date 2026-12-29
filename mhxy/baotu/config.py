# 4排统一的最小化截图范围（相对鼠标当前位置，仅 340 x 175）
OFFSET_LEFT = 120
OFFSET_RIGHT = 220
OFFSET_TOP = 35
OFFSET_BOTTOM = 210

# 复刻 maze.py 的 3.5 倍对比度增强
CONTRAST_FACTOR = 3.5

# 双档纯绿字过滤参数 (g_min, diff_min)
GREEN_MASKS = [
    (180, 80),
    (130, 35),
]

# 单行直识时的目标高度
TARGET_LINE_HEIGHT = 48

# 像素形状模板匹配配置
TEMPLATE_DIR = "map_templates"
TEMPLATE_SIZE = (64, 20)
MAX_TEMPLATES_PER_MAP = 3
TEMPLATE_MATCH_THRESHOLD = 0.58

# 慢速识别提示阈值（秒）：只有识别超过 2 秒还没出结果时才打印“正在识别中”，快速识别时不刷屏
SLOW_SCAN_HINT_DELAY = 2.0

# 防连按防抖冷却时间（秒）
SCAN_SUCCESS_COOLDOWN = 0.6
SKIP_COOLDOWN = 0.3

# 单个包裹的行列数 (4行 x 5列 = 20格，索引从 1,1 到 4,5)
BAG_ROWS = 4
BAG_COLS = 5

# 调试截图设置：仅在识别失败时自动保存原图 + 绿字图到 debug_crops
SAVE_FAILED_DEBUG = True
SAVE_ALL_DEBUG = False
DEBUG_IMAGE_DIR = "debug_crops"
