package dz.connectedrelief.app

import dz.connectedrelief.protocol.Exchange

/** Only the radio carrier is simulated. Both sides run the production frame exchange and Room spool. */
internal suspend fun encounter(left: Repository, right: Repository) {
    val toLeft = ArrayDeque<ByteArray>()
    val toRight = ArrayDeque<ByteArray>()
    var clock = 0L
    val a = Exchange(left.relaySpool(), { clock }, { toRight.addLast(it) })
    val b = Exchange(right.relaySpool(), { clock }, { toLeft.addLast(it) })
    a.start()
    b.start()
    repeat(8) {
        while (toLeft.isNotEmpty() || toRight.isNotEmpty()) {
            if (toLeft.isNotEmpty()) a.receive(toLeft.removeFirst())
            if (toRight.isNotEmpty()) b.receive(toRight.removeFirst())
        }
        clock += 400
        a.tick()
        b.tick()
    }
}
