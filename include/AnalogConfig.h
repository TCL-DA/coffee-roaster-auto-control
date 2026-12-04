#include <Adafruit_MCP4725.h>

Adafruit_MCP4725 dac_airflow; // DAC cho lưu lượng không khí
Adafruit_MCP4725 dac_gas;     // DAC cho khí gas


#define AI_CAL_FILE              "/ai_cal.txt"
#define AI_CAL_MIN_RAW           500
#define AI_CAL_MAX_RAW           4095
#define AI_CAL_MIN_SPAN_RAW      80
#define AI_CAL_ZERO_MAX_PERCENT  3   // mốc 0% trên thẻ cao hơn 3% thang đo = rác do bản cũ học nhầm → bỏ
#define AI_CAL_MAX_BOOT_PERCENT  90  // mốc 100% đọc từ thẻ thấp hơn 90% mặc định lúc build = do học nhầm → bỏ

// v3.16.1 (04/12/2026, chủ máy: "cấm board tự học mà lấy min max do mình tự cài"): board KHÔNG còn tự học mốc núm và
// KHÔNG ghi /ai_cal.txt nữa. File cũ trên thẻ (bản ≤ v3.16.0 học ra) chỉ còn được ĐỌC một lần lúc khởi động để làm dải
// dự phòng + số khởi điểm điền lên HMI. Dải thật = Min / Max thợ cài trên HMI ($M65..$M70, vrCalRange()).
static uint16_t aiCalMinRaw[3] = {0, 0, 0};

static bool analogCalValidRange(uint16_t minRaw, uint16_t maxRaw) {
    return maxRaw >= AI_CAL_MIN_RAW && maxRaw <= AI_CAL_MAX_RAW && maxRaw > minRaw && (maxRaw - minRaw) >= AI_CAL_MIN_SPAN_RAW;
}

void analogCalLoadFromSD() {
    // Mặc định lúc build (Define.h, theo board) — sàn để lọc mốc 100% đã bị co trên thẻ.
    const uint16_t airDef = CH1AInMax, drumDef = CH2AInMax, gasDef = CH3AInMax;
    aiCalMinRaw[0] = 0;
    aiCalMinRaw[1] = 0;
    aiCalMinRaw[2] = 0;

    if (!chSDFlag || !SD.exists(AI_CAL_FILE)) return;

    File f = SD.open(AI_CAL_FILE, FILE_READ);
    if (!f) return;

    char line[80];
    size_t len = f.readBytesUntil('\n', line, sizeof(line) - 1);
    line[len] = '\0';
    f.close();

    uint16_t airMin = 0, airMax = 0, drumMin = 0, drumMax = 0, gasMin = 0, gasMax = 0;
    int fields = sscanf(line, "%hu %hu %hu %hu %hu %hu", &airMin, &airMax, &drumMin, &drumMax, &gasMin, &gasMax);

    if (fields == 3) {
        uint16_t oldAirMax = airMin;
        uint16_t oldDrumMax = airMax;
        uint16_t oldGasMax = drumMin;
        airMax = oldAirMax;
        drumMax = oldDrumMax;
        gasMax = oldGasMax;
        airMin = drumMin = gasMin = 0;
    }

    if (fields == 3 || fields == 6) {
        // Mốc 0% cũ trên thẻ có thể đã bị học sai do thợ đỗ VR ở mức thấp lâu.
        // Đáy thật chỉ lệch vài count; cao hơn 3% thang đo là rác → bỏ (v3.16.1: không ghi lại file).
        if (airMin  > (uint16_t)(((uint32_t)airMax  * AI_CAL_ZERO_MAX_PERCENT) / 100)) { airMin  = 0; }
        if (drumMin > (uint16_t)(((uint32_t)drumMax * AI_CAL_ZERO_MAX_PERCENT) / 100)) { drumMin = 0; }
        if (gasMin  > (uint16_t)(((uint32_t)gasMax  * AI_CAL_ZERO_MAX_PERCENT) / 100)) { gasMin  = 0; }

        // Mốc 100% cũ trên thẻ có thể đã bị HẠ nhầm (bản ≤ v3.12.0 học đỉnh ở bất kỳ mức ≥ 90%: thợ đỗ
        // gió/gas 93% → mốc tụt dần). Thấp hơn 90% mặc định → bỏ, dùng mặc định.
        if (airMax  < (uint16_t)(((uint32_t)airDef  * AI_CAL_MAX_BOOT_PERCENT) / 100)) { airMax  = airDef; }
        if (drumMax < (uint16_t)(((uint32_t)drumDef * AI_CAL_MAX_BOOT_PERCENT) / 100)) { drumMax = drumDef; }
        if (gasMax  < (uint16_t)(((uint32_t)gasDef  * AI_CAL_MAX_BOOT_PERCENT) / 100)) { gasMax  = gasDef; }

        if (analogCalValidRange(airMin, airMax)) {
            aiCalMinRaw[0] = airMin;
            CH1AInMax = airMax;
        }
        if (analogCalValidRange(drumMin, drumMax)) {
            aiCalMinRaw[1] = drumMin;
            CH2AInMax = drumMax;
        }
        if (analogCalValidRange(gasMin, gasMax)) {
            aiCalMinRaw[2] = gasMin;
            CH3AInMax = gasMax;
        }
    }

    if (enDebug) {
        SerialComputer.print("AI CAL loaded: air=");
        SerialComputer.print(aiCalMinRaw[0]);
        SerialComputer.print("-");
        SerialComputer.print(CH1AInMax);
        SerialComputer.print(" drum=");
        SerialComputer.print(aiCalMinRaw[1]);
        SerialComputer.print("-");
        SerialComputer.print(CH2AInMax);
        SerialComputer.print(" gas=");
        SerialComputer.print(aiCalMinRaw[2]);
        SerialComputer.print("-");
        SerialComputer.println(CH3AInMax);
    }
}

// ── v3.16.0 (04/12/2026) — chỉnh mốc núm VR trên HMI + đọc VR mượt ─────────────────────────────────────────────
// Chủ máy 04/12: "trên cấu hình, cho phép cài min max của VR, raw value ... 1 ô max, 1 ô min, và 1 ô hiển thị dữ liệu raw
// real time ... chỉnh độ nhạy lên mức tối đa, để vặn biến trở xem giá trị % trên màn hình nó mượt nhất có thể".
//
// · ĐỌC: mỗi kênh lấy trung bình VR_OVERSAMPLE mẫu ADC (vẫn thang 10 bit như cũ → mốc trên /ai_cal.txt và CHxAInMax
//   của Define.h còn đúng), rồi lọc EMA TỰ THÍCH NGHI: hệ số = |lệch| / VR_EMA_FULL_RAW, kẹp VR_EMA_MIN..1 — vặn nhanh
//   thì bám ngay, vặn chậm trễ ~0,4 %, đứng yên lọc mạnh nên số không rung. Bản v3.15: 1 mẫu, EMA 0,5 cố định.
// · MỐC: thợ khai trên HMI (Cài đặt › Hệ thống › Máy, thẻ "Knob calibration"), đơn vị raw:
//     $M65 / $M66 gas min / max · $M67 / $M68 gió · $M69 / $M70 trống.
//   Cặp hợp lệ (max ≤ 4095, max − min ≥ VR_CAL_MIN_SPAN) → dùng nó. Cặp 0/0 hoặc vô lý → dải CỐ ĐỊNH (/ai_cal.txt cũ nếu
//   có, không thì mặc định theo board Define.h: 0..630 V300 / 0..650 V400). v3.16.1: KHÔNG còn tự học ở bất kỳ trường hợp
//   nào. Lần đầu bật với HMI có ô mà cả 6 ô = 0 → board ghi dải đang dùng lên 6 ô để thợ thấy số khởi điểm (vrCalInitHMI).
// · LÊN MÀN: W40141..W40143 = raw đã lọc (gas, gió, trống) · W40144..W40146 = % ×10 (lẻ 0,1 %) cùng thứ tự.
//   % điều khiển (gasPercent…) và % màn chính W40065..67 vẫn là SỐ NGUYÊN, đổi từng 1 % với trễ VR_INT_HYST_X10 —
//   hết nhảy bậc 2 % và hết rung số như v3.15 (trễ 1 % cũ nuốt mất bước lẻ). Về hết núm luôn ra đúng 0 % / 100 %.
#define VR_OVERSAMPLE       16      // mẫu ADC mỗi kênh mỗi vòng
#define VR_EMA_FULL_RAW     6.0f    // lệch ≥ 6 count (≈ 1 %) → bám ngay (hệ số 1)
#define VR_EMA_MIN          0.15f   // đứng yên: hệ số nhỏ nhất (lọc mạnh nhiễu ±1 count)
#define VR_CAL_MIN_SPAN     50      // mốc tay: max − min tối thiểu (count)
#define VR_EDGE_X10         5       // cách đáy / đỉnh ≤ 0,5 % → chốt 0 % / 100 %
#define VR_INT_HYST_X10     6       // % nguyên chỉ đổi khi lệch ≥ 0,6 % so với số đang dùng
#define VR_CAL_M_FIRST      65      // $M65..$M70
#define VR_CAL_M_COUNT      6
#define VR_SHOW_W_FIRST     141     // W40141..W40146 (thanh ghi Modbus 140..145)
#define VR_CAL_READ_MS      500UL
#define VR_SHOW_MS          150UL
// HMI đời cũ (MACHINE_OPT_FIXED khác 0, vd env may3kg): KHÔNG có ô mốc núm; HMI CMS cũ (M06 / M07 / Ba Lan) còn dùng
// $M65 / $M70 cho việc khác (soát 04/12/2026) → tắt hẳn đọc / ghi 6 ô mốc + W40141..146, dùng dải cố định.
#define VR_CAL_HMI          (MACHINE_OPT_FIXED == 0)

static float    vrFilt[3]      = {0, 0, 0};          // raw đã lọc — kênh 0 gió (CH1), 1 trống (CH2), 2 gas (CH3)
static bool     vrFiltInit     = false;
static uint16_t vrCalM[VR_CAL_M_COUNT] = {0};        // bản chép $M65..$M70
static bool     vrCalHmiOk     = false;              // đã đọc được $M65..$M70 ít nhất 1 lần
static int16_t  aiLastPercent[3] = {0, 0, 0};        // % nguyên đang dùng (trễ VR_INT_HYST_X10)

// Kênh firmware (0 gió, 1 trống, 2 gas) → vị trí ô min trong $M65..$M70 (thứ tự trên màn: gas, gió, trống)
static const uint8_t VR_CAL_IDX[3] = {2, 4, 0};
// Thứ tự lên màn W40141.. (gas, gió, trống) → kênh firmware
static const uint8_t VR_SHOW_CH[3] = {2, 0, 1};
static const uint32_t VR_PIN[3]    = {CH1_ANALOG, CH2_ANALOG, CH3_ANALOG};

static float vrReadAvg(uint32_t pin) {
    uint32_t sum = 0;
    for (uint8_t i = 0; i < VR_OVERSAMPLE; i++) sum += analogRead(pin);
    return (float)sum / (float)VR_OVERSAMPLE;
}

// Đọc + lọc cả 3 kênh mỗi vòng (kể cả kênh không theo núm: thợ vẫn xem được raw khi chỉnh mốc).
static void vrSampleAll() {
    for (uint8_t ch = 0; ch < 3; ch++) {
        float x = vrReadAvg(VR_PIN[ch]);
        if (!vrFiltInit) { vrFilt[ch] = x; continue; }
        float a = fabsf(x - vrFilt[ch]) / VR_EMA_FULL_RAW;
        if (a < VR_EMA_MIN) a = VR_EMA_MIN;
        if (a > 1.0f) a = 1.0f;
        vrFilt[ch] += a * (x - vrFilt[ch]);
    }
    vrFiltInit = true;
}

static uint16_t vrRawRounded(uint8_t ch) { return (uint16_t)(vrFilt[ch] + 0.5f); }

// Mốc tay trên HMI cho kênh ch: true nếu cặp min/max hợp lệ.
static bool vrCalManual(uint8_t ch, uint16_t *mn, uint16_t *mx) {
    if (!vrCalHmiOk) return false;
    uint16_t a = vrCalM[VR_CAL_IDX[ch]], b = vrCalM[VR_CAL_IDX[ch] + 1];
    if (b > AI_CAL_MAX_RAW || b < a || (uint16_t)(b - a) < VR_CAL_MIN_SPAN) return false;
    *mn = a; *mx = b;
    return true;
}

// Mốc đang dùng cho kênh ch: Min / Max thợ cài trên HMI nếu hợp lệ, không thì dải CỐ ĐỊNH (thẻ cũ / mặc định board).
// KHÔNG tự học (v3.16.1). Trả false khi dải dự phòng cũng vô lý (khi đó % = 0 cho an toàn).
static bool vrCalRange(uint8_t ch, uint16_t *mn, uint16_t *mx) {
    if (vrCalManual(ch, mn, mx)) return true;
    *mn = aiCalMinRaw[ch];
    *mx = (ch == 0) ? CH1AInMax : (ch == 1) ? CH2AInMax : CH3AInMax;
    return analogCalValidRange(*mn, *mx);
}

static int16_t vrPctX10Calc(float raw, uint16_t mn, uint16_t mx) {
    if (mx <= mn) return 0;
    float p = (raw - (float)mn) * 1000.0f / (float)(mx - mn);
    if (p <= (float)VR_EDGE_X10) return 0;
    if (p >= (float)(1000 - VR_EDGE_X10)) return 1000;
    return (int16_t)(p + 0.5f);
}

// % nguyên cho điều khiển: đổi từng 1 %, trễ 0,6 % (không lật qua lại ở ranh), biên 0 / 100 chốt ngay.
static int16_t vrPercentInt(uint8_t ch, int16_t x10) {
    int16_t last = aiLastPercent[ch];
    if (x10 <= 0) last = 0;
    else if (x10 >= 1000) last = 100;
    else if (abs(x10 - last * 10) >= VR_INT_HYST_X10) last = (int16_t)((x10 + 5) / 10);
    aiLastPercent[ch] = last;
    return last;
}

// Kênh đang theo núm: mốc (tay / cố định) → % nguyên.
static int16_t vrPercent(uint8_t ch) {
    uint16_t mn, mx;
    if (!vrCalRange(ch, &mn, &mx)) { aiLastPercent[ch] = 0; return 0; }
    return vrPercentInt(ch, vrPctX10Calc(vrFilt[ch], mn, mx));
}

// Đọc $M65..$M70 mỗi VR_CAL_READ_MS (gọi trong loop, sau rwMemHMI).
void vrCalReadHMI() {
    if (!VR_CAL_HMI) return;
    static uint32_t last = 0;
    if (vrCalHmiOk && millis() - last < VR_CAL_READ_MS) return;
    last = millis();
    if (nodeHMI.readHoldingRegisters(2000 + VR_CAL_M_FIRST, VR_CAL_M_COUNT) != nodeHMI.ku8MBSuccess) return;
    for (uint8_t i = 0; i < VR_CAL_M_COUNT; i++) vrCalM[i] = nodeHMI.getResponseBuffer(i);
    vrCalHmiOk = true;
}

// Lúc khởi động (sau analogCalLoadFromSD): HMI có 6 ô mà cả 6 = 0 → ghi mốc đang dùng lên cho thợ thấy số khởi điểm.
void vrCalInitHMI() {
    if (!VR_CAL_HMI) return;
    vrCalReadHMI();
    if (!vrCalHmiOk) return;
    for (uint8_t i = 0; i < VR_CAL_M_COUNT; i++) if (vrCalM[i] != 0) return;
    uint16_t v[VR_CAL_M_COUNT];
    v[0] = aiCalMinRaw[2]; v[1] = CH3AInMax;     // gas
    v[2] = aiCalMinRaw[0]; v[3] = CH1AInMax;     // gió
    v[4] = aiCalMinRaw[1]; v[5] = CH2AInMax;     // trống
    for (uint8_t i = 0; i < VR_CAL_M_COUNT; i++) nodeHMI.setTransmitBuffer(i, v[i]);
    if (nodeHMI.writeMultipleRegisters(2000 + VR_CAL_M_FIRST, VR_CAL_M_COUNT) == nodeHMI.ku8MBSuccess) {
        for (uint8_t i = 0; i < VR_CAL_M_COUNT; i++) vrCalM[i] = v[i];
        if (enDebug) SerialComputer.println("VR CAL: wrote current range to HMI $M65..$M70");
    }
}

// Raw + % ×10 lên W40141..W40146 mỗi VR_SHOW_MS khi có đổi (gọi trong loop, sau rwHMI_2).
void vrShowHMI() {
    if (!VR_CAL_HMI) return;
    static uint32_t last = 0;
    static uint16_t sent[6] = {0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF};
    if (millis() - last < VR_SHOW_MS) return;
    last = millis();
    uint16_t v[6];
    bool diff = false;
    for (uint8_t i = 0; i < 3; i++) {
        uint8_t ch = VR_SHOW_CH[i];
        uint16_t mn, mx;
        bool ok = vrCalRange(ch, &mn, &mx);
        v[i] = vrRawRounded(ch);
        v[i + 3] = ok ? (uint16_t)vrPctX10Calc(vrFilt[ch], mn, mx) : 0;
    }
    for (uint8_t i = 0; i < 6; i++) if (v[i] != sent[i]) diff = true;
    if (!diff) return;
    for (uint8_t i = 0; i < 6; i++) nodeHMI.setTransmitBuffer(i, v[i]);
    if (nodeHMI.writeMultipleRegisters(VR_SHOW_W_FIRST - 1, 6) == nodeHMI.ku8MBSuccess) {
        for (uint8_t i = 0; i < 6; i++) sent[i] = v[i];
    }
}

void analogConfig() {
    // Địa chỉ cho các module MCP4725
#if MACHINE_HAS_GAS_CONTROL
    dac_gas.begin(0x61);      // Cấu hình cho DAC khí gas (địa chỉ 0x61)

#endif
#if MACHINE_HAS_AIRFLOW_CONTROL
    dac_airflow.begin(0x60);  // Cấu hình cho DAC lưu lượng không khí (địa chỉ 0x60)

#endif
    SerialComputer.println("=> Analog OK");
}

void analogOut() {
    // ── Slew rate limiter cho gas ────────────────────────────────
    static float gasCurrent = 0;
    static bool  gasFirstRun = true;
    static uint32_t lastGasTime = 0;

    // Fix #2: boot init — snap về gasPercent thực tế, tránh ramp từ 0
    if (gasFirstRun) {
        gasCurrent   = (float)gasPercent;
        gasFirstRun  = false;
        lastGasTime  = millis();
    }

    uint32_t now = millis();
    float dt = (float)(now - lastGasTime);
    lastGasTime = now;

    // Fix #1: bypass khi relay gas đóng (START_GAS_BTN_R == 0)
    // → snap ngay về gasPercent, không để state bị stale khi bật lại
    if (START_GAS_BTN_R == 0) {
        gasCurrent = (float)gasPercent;
    } else {
        float maxDrop = 0.02f * dt;      // giảm tối đa: 100% / 5s
        float maxRise = 0.033333f * dt;  // tăng tối đa: 100% / 3s
        if ((float)gasPercent < gasCurrent)
            gasCurrent = max((float)gasPercent, gasCurrent - maxDrop);
        else
            gasCurrent = min((float)gasPercent, gasCurrent + maxRise);
    }
#if MACHINE_HAS_GAS_CONTROL

    // Tính toán giá trị DAC cho khí gas dựa trên phần trăm và maxGasSet_R
    int mapDAC_gas = map((int)gasCurrent, 0, 100, 0, (4095 * maxGasSet_R) / 100);
    dac_gas.setVoltage(mapDAC_gas, false); // Gửi giá trị đến DAC cho khí gas

#else
    gasPercent = 0;
#endif
#if MACHINE_HAS_AIRFLOW_CONTROL

    // Tính toán giá trị DAC cho lưu lượng không khí dựa trên phần trăm
    int mapDAC_airflow = map(airflowPercent, 0, 100, 0, 4095);
    dac_airflow.setVoltage(mapDAC_airflow, false); // Gửi giá trị đến DAC cho lưu lượng không khí

#endif
}

// void analogIn() {
//     // Đọc và làm mượt tín hiệu lưu lượng không khí
//     if (naviSourceAIR == SOURCE_AI_VR) {
//         int rawAirflowAI = analogRead(CH1_ANALOG); 
//         smoothedAirflowAI = (alpha * rawAirflowAI) + (1 - alpha) * smoothedAirflowAI;
//         airflowPercent = constrain(map(smoothedAirflowAI, 0, CH1AInMax, 0, 100), 0, 100);
//     } else if (naviSourceAIR == SOURCE_AI_PC) {
//         airflowPercent = airflowPC;
//     }

//     // Đọc và làm mượt tín hiệu trống
//     if (naviSourceDRUM == SOURCE_AI_VR) {
//         int rawDrumAI = analogRead(CH2_ANALOG);
//         smoothedDrumAI = (alpha * rawDrumAI) + (1 - alpha) * smoothedDrumAI;
//         drumPercent = constrain(map(smoothedDrumAI, 0, CH2AInMax, 0, 100), 0, 100);
//     } else if (naviSourceDRUM == SOURCE_AI_PC) {
//         drumPercent = drumPC;
//     }

//     // Đọc và làm mượt tín hiệu khí gas
//     if (naviSourceGAS == SOURCE_AI_VR) {
//         int rawGasAI = analogRead(CH3_ANALOG);
//         smoothedGasAI = (alpha * rawGasAI) + (1 - alpha) * smoothedGasAI;
//         gasPercent = constrain(map(smoothedGasAI, 0, CH3AInMax, 0, 100), 0, 100);
//     } else if (naviSourceGAS == SOURCE_AI_PC) {
//         gasPercent = gasPC;
//     }
// }

void analogIn() {
    vrSampleAll();   // v3.16.0: đọc + lọc cả 3 núm mỗi vòng (cả kênh không theo núm, để màn chỉnh mốc thấy raw)

    // ── Điều khiển lưu lượng không khí ──────────────────────────
    // Dò PID gió (factory tune, nút W40032) đang chạy → _ftTick() ĐỘC QUYỀN lái gió.
    // 29/11/2026 QC (v3.15.4): thiếu khối này thì lúc CHƯA bật giữ áp hút ($M47 = 0) mỗi vòng gió bị gán lại
    // bằng số chỉnh tay HMI → bộ dò "quét" mà gió đứng yên, bảng pid_ff.txt chỉ học được 1 điểm (đo trên board ảo:
    // 51 bước đều 27 Pa @ gió 20 %). Bản sửa này từng có ở nhánh nháp wip/preheat-ror-draft (761f94a, 30/07/2026)
    // nhưng CHƯA BAO GIỜ gộp vào nhánh chính.
    if (ftState == FT_WARMUP) {
        airflowPercent = 0;              // chờ đầu: ép gió về 0 để áp suất ổn định
    } else if (ftState == FT_RUNNING) {
        airflowPercent = ftCurrentAir;   // quét: gió theo bước Air% hiện tại của bộ dò
    } else if (naviSourceAIR == SOURCE_AI_AUTO) {
        // Chế độ AUTO: vacuumSetFlag_R và vacuumSetpoint_R được set bởi calibProgram()
        // vacuumSetFlag_R=1 → PID điều khiển airflow theo setpoint từ SD profile
        // vacuumSetFlag_R=0 → airflowPercent đã được calibProgram() gán trực tiếp từ SD
#if MACHINE_HAS_VACUUM_SENSOR
        if (optVacuum() && vacuumSetFlag_R == 1) {
            pidAirflowUpdate((float)vacuumSetpoint_R, (float)Diff_Air);
        }
#endif
    } else {
        // Chế độ thủ công (VR hoặc PC): vacuumSetFlag_R từ HMI quyết định
        if (optVacuum() && vacuumSetFlag_R == 1) {
            pidAirflowUpdate(vacuumSetpoint_R, Diff_Air);
        } else if (naviSourceAIR == SOURCE_AI_VR) {
          if (!vrKnobGasAir()) {          // không có núm gió (hoặc thợ chuyển sang HMI): số từ nút +/−
            airflowPercent = constrain(airSpeed_R, 0, 100);
          } else {
            airflowPercent = vrPercent(0);
          }
        } else if (naviSourceAIR == SOURCE_AI_PC) {
            airflowPercent = airflowPC;
        }
    }

    // ── Điều khiển tốc độ trống ──────────────────────────────────
    if (!MACHINE_HAS_DRUM_SPEED_CONTROL) {
        drumPercent = 0;
    } else if (naviSourceDRUM == SOURCE_AI_VR) {
      if (!vrKnobDrum()) {                // VR 2 / không VR: trống theo nút +/− trên HMI
        drumPercent = constrain(drumSpeed_R, 0, 100);
      } else {
        drumPercent = vrPercent(1);
      }
    } else if (naviSourceDRUM == SOURCE_AI_PC) {
        drumPercent = drumPC;
    }

    // ── Điều khiển gas ───────────────────────────────────────────
    if (!MACHINE_HAS_GAS_CONTROL) {
        gasPercent = 0;
    } else if (naviSourceGAS == SOURCE_AI_VR) {
      if (!vrKnobGasAir()) {
        gasPercent = constrain(burnerValue_R, 0, 100);
      } else {
        gasPercent = vrPercent(2);
      }
    } else if (naviSourceGAS == SOURCE_AI_PC) {
        gasPercent = gasPC;
    }
}
