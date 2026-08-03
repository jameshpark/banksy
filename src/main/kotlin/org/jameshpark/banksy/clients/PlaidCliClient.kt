package org.jameshpark.banksy.clients

import com.fasterxml.jackson.databind.JsonNode
import com.fasterxml.jackson.module.kotlin.treeToValue
import java.time.LocalDate
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.withContext
import org.jameshpark.banksy.models.PlaidTransaction
import org.jameshpark.banksy.utils.OBJECT_MAPPER

class PlaidCliClient(private val executable: String = "plaid") {
    fun getTransactions(item: String, accountId: String, bookmark: LocalDate): Flow<PlaidTransaction> = flow {
        val startDate = maxOf(bookmark.plusDays(1), LocalDate.now().minusMonths(MAX_HISTORY_MONTHS))
        var offset = 0

        do {
            val page = listTransactions(item, startDate, LocalDate.now(), offset)
            page.asSequence()
                .filter { it.accountId == accountId && !it.pending }
                .forEach { emit(it) }
            offset += PAGE_SIZE
        } while (page.size == PAGE_SIZE)
    }

    private suspend fun listTransactions(
        item: String,
        startDate: LocalDate,
        endDate: LocalDate,
        offset: Int,
    ): List<PlaidTransaction> = withContext(Dispatchers.IO) {
        val process = ProcessBuilder(
            executable,
            "transactions",
            "list",
            "--item",
            item,
            "--start-date",
            startDate.toString(),
            "--end-date",
            endDate.toString(),
            "--count",
            PAGE_SIZE.toString(),
            "--offset",
            offset.toString(),
            "--json",
        ).start()

        val stdout = process.inputStream.bufferedReader().readText()
        val stderr = process.errorStream.bufferedReader().readText()
        val exitCode = process.waitFor()
        check(exitCode == 0) {
            "Plaid CLI failed (exit $exitCode): ${stderr.trim().ifEmpty { "no error details" }}"
        }

        parseTransactions(stdout)
    }

    internal fun parseTransactions(output: String): List<PlaidTransaction> =
        OBJECT_MAPPER.readerFor(JsonNode::class.java)
            .readValues<JsonNode>(output)
            .readAll()
            .flatMap(::transactionNodes)
            .map { OBJECT_MAPPER.treeToValue(it) }

    private fun transactionNodes(node: JsonNode): List<JsonNode> {
        if (node.isObject && node.has("transactions") && node["transactions"].isArray) {
            return node["transactions"].toList()
        }
        if (node.isArray) {
            if (node.all { it.isObject && it.has("transaction_id") }) {
                return node.toList()
            }
            return node.flatMap(::transactionNodes)
        }
        if (node.isObject) {
            return node.fields().asSequence().flatMap { transactionNodes(it.value).asSequence() }.toList()
        }
        return emptyList()
    }

    companion object {
        private const val PAGE_SIZE = 500
        private const val MAX_HISTORY_MONTHS = 24L
    }
}
