package org.jameshpark.banksy.models

import com.fasterxml.jackson.annotation.JsonProperty
import java.math.BigDecimal
import java.time.LocalDate

data class PlaidTransaction(
    @JsonProperty("account_id")
    val accountId: String,
    @JsonProperty("transaction_id")
    val transactionId: String,
    val amount: BigDecimal,
    val date: LocalDate,
    val name: String,
    @JsonProperty("merchant_name")
    val merchantName: String? = null,
    @JsonProperty("original_description")
    val originalDescription: String? = null,
    val pending: Boolean = false,
)
