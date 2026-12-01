#pragma once

// rightSteps / leftSteps は STS3032 の steps/s（±7000）。正が前進、0 が停止。
int setMotorSpeed(int rightPulse, int leftPulse);
void motorsSetup();
void motorsLoop();
