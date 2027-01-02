# Every app keeps its files in a folder of its own on the SD card. A repository
# with another name than the template's is an app: it must not keep its folder,
# nor the /test the templates had before.
execute_process(COMMAND git remote get-url origin
                WORKING_DIRECTORY ${CMAKE_CURRENT_LIST_DIR}
                OUTPUT_VARIABLE ORIGIN_URL OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
file(READ ${CMAKE_CURRENT_LIST_DIR}/aconfig.c ACONFIG_C)
if(ORIGIN_URL AND NOT ORIGIN_URL MATCHES "[/:]md-framebuffer-template(\\.git)?/?$" AND
   ACONFIG_C MATCHES "ACONFIG_PARAM_FOLDER,[ \r\n]*SETTINGS_TYPE_STRING,[ \r\n]*\"/(test|md-framebuffer-template|md-microfirmware-template)\"")
    message(FATAL_ERROR "Give this app a folder of its own on the SD card: change the default of ACONFIG_PARAM_FOLDER in rp/src/aconfig.c to a name no other app uses.")
endif()
