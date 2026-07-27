# 配置头与资源清单在 CMake 配置阶段生成，直接运行 idf.py build 也不会漏掉配置更新。
find_package(Python3 COMPONENTS Interpreter REQUIRED)

set(CONFIG_INPUTS
    "${CMAKE_CURRENT_LIST_DIR}/../control/servo.json"
    "${CMAKE_CURRENT_LIST_DIR}/../control/rgb.json"
    "${CMAKE_CURRENT_LIST_DIR}/../control/encoder.json"
    "${CMAKE_CURRENT_LIST_DIR}/../control/modeSelect.json"
    "${CMAKE_CURRENT_LIST_DIR}/../gen_config.py"
)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${CONFIG_INPUTS})

set(GENERATED_CONFIG "${CMAKE_CURRENT_BINARY_DIR}/app_config.h")
set(GENERATED_ASSETS "${CMAKE_CURRENT_BINARY_DIR}/app_assets.cmake")
execute_process(
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/../gen_config.py"
            --input-dir control
            --output "${GENERATED_CONFIG}"
            --cmake-output "${GENERATED_ASSETS}"
    RESULT_VARIABLE CONFIG_RESULT
    OUTPUT_VARIABLE CONFIG_STDOUT
    ERROR_VARIABLE CONFIG_STDERR
)
if(NOT CONFIG_RESULT EQUAL 0)
    message(FATAL_ERROR "Configuration generation failed:\n${CONFIG_STDERR}")
endif()
include("${GENERATED_ASSETS}")

file(GLOB APP_SOURCES CONFIGURE_DEPENDS "*.c")
file(GLOB HAL_SOURCES CONFIGURE_DEPENDS "hal/*.c")
set(NET_SOURCES
    "net/minimax_gateway_client.c"
    "net/net_time_sync.c"
    "net/net_wifi.c"
)
set(AUDIO_ASSETS
    "audio_assets/warning_too_close.pcm"
)
set(TEXT_ASSETS
    "certs/minimax_gateway_ca.pem"
)

idf_component_register(SRCS ${APP_SOURCES} ${HAL_SOURCES} ${NET_SOURCES} ${CONFIGURED_IMAGE_SOURCES}
                       INCLUDE_DIRS "${CMAKE_CURRENT_BINARY_DIR}" "."
                       REQUIRES driver esp_driver_rmt esp_driver_ledc esp_driver_gpio
                                esp_driver_spi esp_driver_i2s esp_timer lvgl
                                esp_http_client esp_wifi esp_netif nvs_flash
                                mbedtls json
                       EMBED_FILES ${AUDIO_ASSETS}
                       EMBED_TXTFILES ${TEXT_ASSETS})
