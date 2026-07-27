/**
 * hal_hcsr04.c — HC-SR04 超声波测距传感器驱动
 *
 * 测量原理：
 *   1. Trig 发送 10μs 脉冲
 *   2. Echo 收到反射波后变为高电平，宽度 = 往返时间
 *   3. distance_cm = echo_time_us × 0.01715（声速 343m/s）
 *
 * GPIO：Trig=GPIO8, Echo=GPIO9（Echo 必须先降压到 3.3V）
 * 测量范围：2cm ~ 400cm
 * Echo 脉宽由 GPIO 双边沿中断捕获，调用任务通过信号量等待，不占用 CPU 忙等。
 */

#include <stdbool.h>
#include "hal_hcsr04.h"
#include "driver/gpio.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "rom/ets_sys.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#define HCSR04_TRIG_GPIO   8
#define HCSR04_ECHO_GPIO   9
#define HCSR04_TIMEOUT_MS  40
#define HCSR04_SPEED_CM_US 0.01715 /* 声速 343m/s / 2 */

static const char *TAG = "HAL_HCSR04";

static volatile bool s_initialized = false;
static SemaphoreHandle_t s_echo_done = NULL;
static volatile int64_t s_echo_rise_us = 0;
static volatile int64_t s_echo_pulse_us = 0;

static void hcsr04_echo_isr(void *arg)
{
    int level = gpio_get_level(HCSR04_ECHO_GPIO);
    int64_t now_us = esp_timer_get_time();

    if (level) {
        s_echo_rise_us = now_us;
        return;
    }

    if (s_echo_rise_us > 0 && now_us > s_echo_rise_us) {
        s_echo_pulse_us = now_us - s_echo_rise_us;
        BaseType_t task_woken = pdFALSE;
        xSemaphoreGiveFromISR(s_echo_done, &task_woken);
        if (task_woken == pdTRUE) {
            portYIELD_FROM_ISR();
        }
    }
}

hal_err_t hal_hcsr04_init(void)
{
    if (s_initialized) return HAL_OK;

    s_echo_done = xSemaphoreCreateBinary();
    if (!s_echo_done) {
        return HAL_ERR_NO_MEM;
    }

    gpio_config_t trig_conf = {
        .pin_bit_mask = 1ULL << HCSR04_TRIG_GPIO,
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    if (gpio_config(&trig_conf) != ESP_OK) {
        vSemaphoreDelete(s_echo_done);
        s_echo_done = NULL;
        return HAL_ERR;
    }
    gpio_set_level(HCSR04_TRIG_GPIO, 0);

    gpio_config_t echo_conf = {
        .pin_bit_mask = 1ULL << HCSR04_ECHO_GPIO,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_ANYEDGE,
    };
    if (gpio_config(&echo_conf) != ESP_OK) {
        vSemaphoreDelete(s_echo_done);
        s_echo_done = NULL;
        return HAL_ERR;
    }

    esp_err_t err = gpio_install_isr_service(0);
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
        vSemaphoreDelete(s_echo_done);
        s_echo_done = NULL;
        return HAL_ERR;
    }
    if (gpio_isr_handler_add(HCSR04_ECHO_GPIO, hcsr04_echo_isr, NULL) != ESP_OK) {
        vSemaphoreDelete(s_echo_done);
        s_echo_done = NULL;
        return HAL_ERR;
    }

    s_initialized = true;
    ESP_LOGI(TAG, "HC-SR04 initialized: Trig=GPIO%d Echo=GPIO%d (edge capture)",
             HCSR04_TRIG_GPIO, HCSR04_ECHO_GPIO);
    return HAL_OK;
}

hal_err_t hal_hcsr04_deinit(void)
{
    if (!s_initialized) return HAL_OK;
    gpio_isr_handler_remove(HCSR04_ECHO_GPIO);
    if (s_echo_done) {
        vSemaphoreDelete(s_echo_done);
        s_echo_done = NULL;
    }
    s_initialized = false;
    return HAL_OK;
}

float hal_hcsr04_get_distance_cm(void)
{
    if (!s_initialized) return -1;

    while (xSemaphoreTake(s_echo_done, 0) == pdTRUE) {
        // 清除上一轮可能遗留的完成信号。
    }
    s_echo_rise_us = 0;
    s_echo_pulse_us = 0;

    /* 1. 发送 Trig 脉冲 */
    gpio_set_level(HCSR04_TRIG_GPIO, 0);
    ets_delay_us(2);
    gpio_set_level(HCSR04_TRIG_GPIO, 1);
    ets_delay_us(10);
    gpio_set_level(HCSR04_TRIG_GPIO, 0);

    /* 2. 等待 ISR 捕获完整 Echo 脉宽；等待期间当前任务让出 CPU。 */
    if (xSemaphoreTake(s_echo_done, pdMS_TO_TICKS(HCSR04_TIMEOUT_MS)) != pdTRUE) {
        return -1;
    }

    /* 3. 计算距离 */
    float dist = (float)s_echo_pulse_us * HCSR04_SPEED_CM_US;
    if (dist < 2.0f || dist > 400.0f) return -1;
    return dist;
}
