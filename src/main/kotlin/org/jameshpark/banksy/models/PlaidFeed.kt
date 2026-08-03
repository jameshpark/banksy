package org.jameshpark.banksy.models

data class PlaidFeed(
    val feedName: FeedName,
    val item: String,
    val accountId: String,
) : Feed {
    override fun getBookmarkName(): String = feedName.name
}
