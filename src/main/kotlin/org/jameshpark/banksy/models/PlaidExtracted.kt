package org.jameshpark.banksy.models

data class PlaidExtracted(private val plaidTransaction: PlaidTransaction) : Extracted {
    override suspend fun toTransaction() = with(plaidTransaction) {
        val description = merchantName ?: name
        Transaction(
            date = date,
            description = description,
            amount = amount.abs(),
            category = categoryFrom(description),
            type = if (amount.signum() >= 0) TransactionType.DEBIT else TransactionType.CREDIT,
            originHash = transactionId.hash(),
        )
    }
}
