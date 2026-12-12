package dz.connectedrelief.app

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import dz.connectedrelief.protocol.nowSeconds
import kotlinx.coroutines.*

/** Android can resume queued uploads when connectivity returns after the app process exits. */
class GatewayUploadJob : JobService() {
    companion object {
        private const val JOB_ID = 2101

        fun schedule(context: Context) {
            val scheduler = context.getSystemService(JobScheduler::class.java)
            if (scheduler.getPendingJob(JOB_ID) == null) {
                val job = JobInfo.Builder(JOB_ID, ComponentName(context, GatewayUploadJob::class.java))
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .setPersisted(true)
                    .build()
                scheduler.schedule(job)
            }
        }
    }

    private var upload: Job? = null

    override fun onStartJob(params: JobParameters): Boolean {
        val repo = (application as ReliefApp).repo
        upload = CoroutineScope(Dispatchers.Main).launch {
            val retry = try {
                val base = repo.gatewayUrl
                if (base.isNotEmpty() && repo.store.hasPendingUploads(nowSeconds())) {
                    repo.gateway.sync(base)
                }
                repo.gatewayUrl.isNotEmpty() && repo.store.hasPendingUploads(nowSeconds())
            } catch (cancel: CancellationException) {
                throw cancel
            } catch (_: Exception) {
                true
            }
            jobFinished(params, retry)
        }
        return true
    }

    override fun onStopJob(params: JobParameters): Boolean {
        upload?.cancel()
        return true
    }
}
