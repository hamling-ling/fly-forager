#include "motors.h"

#include <Arduino.h>
#include <Arduino_RouterBridge.h>


// STS3032 駆動。flycar_q の motors を移植（face 連携だけ外した）。
// バスは Serial1 (D0/D1) → URT-2 ヘッダ → サーボ。
// コンソールは Monitor。Serial はコンソールの別名なのでバスに使わない。
// サーボはモード 1（速度閉ループ）に設定済み。ここでは GOAL_SPEED へ
// steps/s を書くだけで、ヒンジ補正も不感帯もない（前後同一の指令則）。
//
// 左右の ID は実車の取り付けどおり（2026-11-29 確認）：右 = ID 1、左 = ID 2。
// 符号：2026-11-29 の実走で確定した。前進指令で両輪とも上側が後ろへ動いた
// （前後まるごと逆）ので、両方の符号を当初の予測から反転させてある。
// 青の逃避（後退指令）で前へ回ることも、同じ反転で説明が付く。
static const int ID_RIGHT = 1;
static const int ID_LEFT = 2;
static const int SIGN_RIGHT = 1;
static const int SIGN_LEFT = -1;

static const uint8_t ADDR_TORQUE_ENABLE = 40;
static const uint8_t ADDR_GOAL_SPEED = 46;
static const uint8_t INST_WRITE = 0x03;
static const uint8_t INST_SYNC_WRITE = 0x83;
static const uint8_t BROADCAST_ID = 0xFE;
static const int MAX_STEPS = 7000;

// 来ている指令はそのまま出し続ける。
// Python が止まったときは 3 秒で車輪を止める。
static const unsigned long WATCHDOG_MS = 3000;

static unsigned long lastCommandMs = 0;
static int sentRight = 0;
static int sentLeft = 0;
static bool moving = false;

static void sendPacket(const uint8_t *params, int paramLen, uint8_t id,
                       uint8_t inst) {
    // FF FF ID LEN INST PARAMS... CHK。LEN = params + 2。
    uint8_t len = (uint8_t)(paramLen + 2);
    unsigned int sum = id + len + inst;
    Serial1.write(0xFF);
    Serial1.write(0xFF);
    Serial1.write(id);
    Serial1.write(len);
    Serial1.write(inst);
    for (int i = 0; i < paramLen; i++) {
        Serial1.write(params[i]);
        sum += params[i];
    }
    Serial1.write((uint8_t)(~sum));
    Serial1.flush();
}

static uint16_t encodeSpeed(int steps) {
    // 符号-絶対値: bit15 が符号、残りが大きさ。
    if (steps < 0) {
        return (uint16_t)(0x8000 | (-steps));
    }
    return (uint16_t)steps;
}

static void apply(int rightSteps, int leftSteps) {
    rightSteps = constrain(rightSteps, -MAX_STEPS, MAX_STEPS);
    leftSteps = constrain(leftSteps, -MAX_STEPS, MAX_STEPS);
    uint16_t r = encodeSpeed(rightSteps * SIGN_RIGHT);
    uint16_t l = encodeSpeed(leftSteps * SIGN_LEFT);
    // SYNC WRITE: GOAL_SPEED (46) へ 2 バイトずつ、ID_RIGHT と ID_LEFT へ。
    uint8_t params[8];
    params[0] = ADDR_GOAL_SPEED;
    params[1] = 2;
    params[2] = ID_RIGHT;
    params[3] = (uint8_t)(r & 0xFF);
    params[4] = (uint8_t)(r >> 8);
    params[5] = ID_LEFT;
    params[6] = (uint8_t)(l & 0xFF);
    params[7] = (uint8_t)(l >> 8);
    sendPacket(params, 8, BROADCAST_ID, INST_SYNC_WRITE);
    if (rightSteps == sentRight && leftSteps == sentLeft) {
        return;
    }
    sentRight = rightSteps;
    sentLeft = leftSteps;
    Monitor.print("setMotorSpeed L:");
    Monitor.print(leftSteps);
    Monitor.print(" R:");
    Monitor.println(rightSteps);
}

int setMotorSpeed(int rightSteps, int leftSteps) {
    apply(rightSteps, leftSteps);
    lastCommandMs = millis();
    moving = !(rightSteps == 0 && leftSteps == 0);
    return 0;
}

void motorsSetup() {
    Serial1.begin(1000000);
    delay(100);
    // トルク有効化はブロードキャスト WRITE で両台まとめて。
    uint8_t params[2] = {ADDR_TORQUE_ENABLE, 1};
    sendPacket(params, 2, BROADCAST_ID, INST_WRITE);
    apply(0, 0);
    lastCommandMs = millis();
    moving = false;
}

void motorsLoop() {
    if (!moving) {
        return;
    }
    if (millis() - lastCommandMs < WATCHDOG_MS) {
        return;
    }
    apply(0, 0);
    moving = false;
    Monitor.println("watchdog stop");
}
