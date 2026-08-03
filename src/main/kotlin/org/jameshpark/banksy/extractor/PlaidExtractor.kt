package org.jameshpark.banksy.extractor

import java.time.LocalDate
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import org.jameshpark.banksy.clients.PlaidCliClient
import org.jameshpark.banksy.database.Dao
import org.jameshpark.banksy.models.Extracted
import org.jameshpark.banksy.models.PlaidExtracted
import org.jameshpark.banksy.models.PlaidFeed

class PlaidExtractor(
    private val dao: Dao,
    private val plaidClient: PlaidCliClient,
) : Extractor<PlaidFeed> {
    override suspend fun extract(feed: PlaidFeed, fromDate: LocalDate?): Flow<Extracted> {
        val bookmark = fromDate
            ?: dao.getLatestBookmarkByName(feed.getBookmarkName())
            ?: LocalDate.EPOCH
        return plaidClient.getTransactions(feed.item, feed.accountId, bookmark).map(::PlaidExtracted)
    }
}
