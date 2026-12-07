// =====================================================================
//  Prusa MK3S+ 屏幕朗读补丁 (Prusa-Firmware 3.x, Firmware/lcd.cpp)
//
//  思路：在 LCD 驱动最底层维护一份 20x4 的“影子屏幕”，
//  固件往屏幕写什么字符，这里同步记录什么。定时把有变化的行
//  通过 USB 串口发出去：
//
//      A11Y:L0:>Preheat
//      A11Y:L1: Print from SD
//
//  好处：不用一个个改菜单函数；主界面、菜单、弹窗、报错
//  所有屏幕内容都能拿到。代价：约 170 字节 RAM、几百字节 Flash。
//
//  注意：下面的函数名（lcd_set_cursor / lcd_clear / lcd_home /
//  lcd_write / lcd_init / lcd_update）是按 3.x 源码写的，
//  以你 clone 下来的版本为准，找到对应的函数加一行即可。
// =====================================================================


// ---------- 第 1 步：把这一整段粘到 lcd.cpp 靠前的位置（#include 之后） ----------

#define A11Y_COLS 20
#define A11Y_ROWS 4
#define A11Y_FLUSH_MS 150          // 最多每 150ms 发一次，避免刷屏

static char a11y_screen[A11Y_ROWS][A11Y_COLS];   // 当前屏幕内容
static char a11y_sent[A11Y_ROWS][A11Y_COLS];     // 上一次发出去的内容
static uint8_t a11y_col = 0, a11y_row = 0;       // 光标位置
static unsigned long a11y_last_flush = 0;

static inline void a11y_cursor(uint8_t col, uint8_t row)
{
    a11y_col = col;
    a11y_row = row;
}

static void a11y_clear()
{
    memset(a11y_screen, ' ', sizeof(a11y_screen));
    a11y_col = a11y_row = 0;
}

static void a11y_put(uint8_t c)
{
    if (a11y_row < A11Y_ROWS && a11y_col < A11Y_COLS) {
        if (c < 8)                       c = '*';   // 自定义字形（°、箭头、进度条等）
        else if (c < 0x20 || c > 0x7E)   c = ' ';   // 其它不可打印字符
        a11y_screen[a11y_row][a11y_col] = (char)c;
    }
    a11y_col++;                                     // HD44780 写完自动右移
}

// 把有变化的行发到串口
static void a11y_flush()
{
    if (millis() - a11y_last_flush < A11Y_FLUSH_MS) return;
    a11y_last_flush = millis();

    for (uint8_t r = 0; r < A11Y_ROWS; r++) {
        if (memcmp(a11y_screen[r], a11y_sent[r], A11Y_COLS) == 0) continue;
        memcpy(a11y_sent[r], a11y_screen[r], A11Y_COLS);
        // %.20s：最多读 20 个字符，数组不需要以 \0 结尾
        printf_P(PSTR("A11Y:L%d:%.20s\n"), r, a11y_sent[r]);
    }
}


// ---------- 第 2 步：在已有函数里各加一行 ----------

void lcd_set_cursor(uint8_t col, uint8_t row)
{
    a11y_cursor(col, row);              // ← 新加
    // ...原代码不动
}

void lcd_clear(void)
{
    a11y_clear();                       // ← 新加
    // ...原代码不动
}

void lcd_home(void)
{
    a11y_cursor(0, 0);                  // ← 新加
    // ...原代码不动
}

// 所有字符最终都经过这里写到屏幕（lcd_print / lcd_printf_P / lcd_puts_P 都会走到）
void lcd_write(uint8_t value)
{
    a11y_put(value);                    // ← 新加
    // ...原代码不动
}

void lcd_init(void)
{
    // ...原代码不动
    a11y_clear();                       // ← 新加（放在末尾）
    memset(a11y_sent, 0, sizeof(a11y_sent));   // 保证开机后第一次全部发送
}

// LCD 每次刷新都会调用的函数（3.x 里是 lcd_update()）
void lcd_update(uint8_t lcdDrawUpdateOverride)
{
    // ...原代码不动
    a11y_flush();                       // ← 新加（放在末尾）
}


// ---------- 第 3 步：编译、刷机 ----------
//  1. VS Code + CMake Tools，选目标 MK3S_ENGLISH（或 MK3S_MULTILANG），Build
//  2. 生成的 .hex 在 Prusa-Firmware/build/ 下
//  3. 先用串口发 M503 备份设置
//  4. PrusaSlicer → Configuration → Flash printer firmware → 选 .hex
//  5. 想恢复：用同样方法刷回官方 MK3S_MK3S+_FW_x.x.x.hex
//
//  自测：用任意串口工具（PrusaSlicer 自带控制台 / screen / Arduino 串口监视器，
//  115200）连上，转旋钮，应该能看到 A11Y:L... 行。
