package org.jameshpark.banksy.models

import java.math.BigDecimal
import java.time.LocalDate
import kotlinx.coroutines.runBlocking
import kotlin.test.Test
import kotlin.test.assertEquals

class PlaidExtractedTest {
    @Test
    fun `positive Plaid amounts are debits`() = runBlocking {
        val transaction = PlaidExtracted(plaidTransaction(BigDecimal("12.34"))).toTransaction()

        assertEquals(TransactionType.DEBIT, transaction.type)
        assertEquals(BigDecimal("12.34"), transaction.amount)
    }

    @Test
    fun `negative Plaid amounts are credits`() = runBlocking {
        val transaction = PlaidExtracted(plaidTransaction(BigDecimal("-42.00"))).toTransaction()

        assertEquals(TransactionType.CREDIT, transaction.type)
        assertEquals(BigDecimal("42.00"), transaction.amount)
    }

    @Test
    fun `merchant name is preferred and transaction id determines origin hash`() = runBlocking {
        val transaction = PlaidExtracted(
            plaidTransaction(BigDecimal.ONE).copy(name = "Raw description", merchantName = "Merchant")
        ).toTransaction()

        assertEquals("Merchant", transaction.description)
        assertEquals("plaid-transaction-id".hash(), transaction.originHash)
    }

    private fun plaidTransaction(amount: BigDecimal) = PlaidTransaction(
        accountId = "account-id",
        transactionId = "plaid-transaction-id",
        amount = amount,
        date = LocalDate.of(2026, 8, 3),
        name = "Description",
    )
}
