package org.jameshpark.banksy.clients

import java.math.BigDecimal
import java.time.LocalDate
import kotlin.test.Test
import kotlin.test.assertEquals

class PlaidCliClientTest {
    @Test
    fun `parses transactions after a CLI diagnostic JSON object`() {
        val output = """
            {"diagnostic":{"code":"FETCHING_TRANSACTIONS","level":"info"}}
            {"total_transactions":1,"transactions":[{"transaction_id":"transaction-id","account_id":"account-id","amount":12.34,"date":"2026-08-03","name":"Merchant","merchant_name":null,"pending":false}]}
        """.trimIndent()

        val transactions = PlaidCliClient().parseTransactions(output)

        assertEquals(1, transactions.size)
        assertEquals("transaction-id", transactions.single().transactionId)
        assertEquals(BigDecimal("12.34"), transactions.single().amount)
        assertEquals(LocalDate.of(2026, 8, 3), transactions.single().date)
    }
}
