package org.jameshpark.banksy.utils

import com.fasterxml.jackson.databind.DeserializationFeature
import com.fasterxml.jackson.module.kotlin.jacksonObjectMapper

val OBJECT_MAPPER = jacksonObjectMapper()
    .findAndRegisterModules()
    .disable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
