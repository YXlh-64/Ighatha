package dz.connectedrelief.protocol

import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.charset.StandardCharsets

typealias Fields = Map<Int, Any>

fun Fields.num(k: Int) = getValue(k) as Long

fun Fields.int(k: Int, range: IntRange): Int =
    num(k).also { require(it in range.first.toLong()..range.last.toLong()) }.toInt()

fun Fields.bytes(k: Int, length: Int? = null) =
    (getValue(k) as ByteArray).also { require(length == null || it.size == length) }

fun Fields.str(k: Int) = getValue(k) as String

fun Fields.items(k: Int) = getValue(k) as List<*>

@Suppress("UNCHECKED_CAST") fun Any?.fields(): Fields = this as Fields

fun Fields.exact(vararg keys: Int) = require(this.keys == keys.toSet())

fun ByteArray.hex() = joinToString("") { "%02x".format(it) }

fun String.unhex(): ByteArray {
    require(length % 2 == 0)
    return ByteArray(length / 2) { substring(it * 2, it * 2 + 2).toInt(16).toByte() }
}

/** Bounded deterministic CBOR subset. Integer map keys are unsigned, unique and ascending. */
object Cbor {
    fun encode(value: Any): ByteArray {
        val out = ByteArrayOutputStream()
        fun head(major: Int, n: Long) {
            require(n >= 0)
            val size =
                when {
                    n < 24 -> 0
                    n <= 255 -> 1
                    n <= 65535 -> 2
                    n <= 0xffffffffL -> 4
                    else -> 8
                }
            val ai =
                when (size) {
                    0 -> n.toInt()
                    1 -> 24
                    2 -> 25
                    4 -> 26
                    else -> 27
                }
            out.write(major * 32 + ai)
            for (i in size - 1 downTo 0) out.write((n ushr (8 * i)).toInt())
        }
        fun put(v: Any) {
            when (v) {
                is Int -> put(v.toLong())
                is Long -> if (v >= 0) head(0, v) else head(1, -(v + 1))
                is String ->
                    v.toByteArray(Charsets.UTF_8).let {
                        head(3, it.size.toLong())
                        out.write(it)
                    }
                is ByteArray -> {
                    head(2, v.size.toLong())
                    out.write(v)
                }
                is List<*> -> {
                    head(4, v.size.toLong())
                    v.forEach { put(requireNotNull(it)) }
                }
                is Map<*, *> -> {
                    head(5, v.size.toLong())
                    v.keys
                        .map { it as Int }
                        .sorted()
                        .forEach {
                            require(it >= 0)
                            put(it)
                            put(v[it]!!)
                        }
                }
                else -> error("Unsupported CBOR value")
            }
        }
        put(value)
        return out.toByteArray()
    }

    fun decode(raw: ByteArray, limit: Int = 4096): Fields {
        require(raw.size in 1..limit)
        var offset = 0
        fun byte(): Int {
            require(offset < raw.size)
            return raw[offset++].toInt() and 255
        }
        fun read(depth: Int): Any {
            require(depth <= 7)
            val h = byte()
            val ai = h and 31
            val n =
                if (ai < 24) ai.toLong()
                else {
                    require(ai in 24..27)
                    var value = 0L
                    repeat(1 shl (ai - 24)) { value = (value shl 8) or byte().toLong() }
                    val min = listOf(24L, 256L, 65536L, 4294967296L)[ai - 24]
                    require(value >= min)
                    value
                }
            return when (h ushr 5) {
                0 -> n
                1 -> -1L - n
                2,
                3 -> {
                    require(n <= raw.size - offset)
                    val b = raw.copyOfRange(offset, offset + n.toInt())
                    offset += b.size
                    if (h ushr 5 == 2) b
                    else StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(b)).toString()
                }
                4 -> {
                    require(n <= 64)
                    List(n.toInt()) { read(depth + 1) }
                }
                5 -> {
                    require(n <= 32)
                    val result = linkedMapOf<Int, Any>()
                    var last = -1
                    repeat(n.toInt()) {
                        val k = read(depth + 1) as Long
                        require(k > last && k <= 255)
                        last = k.toInt()
                        result[last] = read(depth + 1)
                    }
                    result
                }
                else -> error("Unsupported CBOR major type")
            }
        }
        return read(0).fields().also { require(offset == raw.size) }
    }
}
