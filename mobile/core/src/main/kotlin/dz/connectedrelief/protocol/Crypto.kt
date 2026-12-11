package dz.connectedrelief.protocol

import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec
import org.bouncycastle.crypto.AsymmetricCipherKeyPair
import org.bouncycastle.crypto.hpke.HPKE
import org.bouncycastle.crypto.params.*
import org.bouncycastle.crypto.signers.Ed25519Signer

object Crypto {
    private val rng = SecureRandom()

    fun random(size: Int) = ByteArray(size).also(rng::nextBytes)

    fun hash(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b)

    fun signPublic(seed: ByteArray) =
        Ed25519PrivateKeyParameters(seed, 0).generatePublicKey().encoded!!

    fun boxPublic(seed: ByteArray) =
        X25519PrivateKeyParameters(seed, 0).generatePublicKey().encoded!!

    fun domain(name: String, bytes: ByteArray) =
        (name + "\u0000").toByteArray(Charsets.US_ASCII) + bytes

    fun sign(seed: ByteArray, message: ByteArray): ByteArray =
        Ed25519Signer().run {
            init(true, Ed25519PrivateKeyParameters(seed, 0))
            update(message, 0, message.size)
            generateSignature()
        }

    fun verify(pub: ByteArray, message: ByteArray, signature: ByteArray) =
        Ed25519Signer().run {
            init(false, Ed25519PublicKeyParameters(pub, 0))
            update(message, 0, message.size)
            verifySignature(signature)
        }

    fun aes(
        key: ByteArray,
        nonce: ByteArray,
        aad: ByteArray,
        value: ByteArray,
        encrypt: Boolean,
    ): ByteArray =
        Cipher.getInstance("AES/GCM/NoPadding").run {
            init(
                if (encrypt) Cipher.ENCRYPT_MODE else Cipher.DECRYPT_MODE,
                SecretKeySpec(key, "AES"),
                GCMParameterSpec(128, nonce),
            )
            updateAAD(aad)
            doFinal(value)
        }

    private fun suite() =
        HPKE(HPKE.mode_base, HPKE.kem_X25519_SHA256, HPKE.kdf_HKDF_SHA256, HPKE.aead_AES_GCM256)

    fun wrap(pub: ByteArray, context: ByteArray, key: ByteArray): ByteArray {
        val ctx = suite().setupBaseS(X25519PublicKeyParameters(pub, 0), context)
        return ctx.encapsulation + ctx.seal(context, key)
    }

    fun unwrap(seed: ByteArray, context: ByteArray, wrapped: ByteArray): ByteArray {
        require(wrapped.size == 80)
        val sk = X25519PrivateKeyParameters(seed, 0)
        val ctx =
            suite()
                .setupBaseR(
                    wrapped.copyOfRange(0, 32),
                    AsymmetricCipherKeyPair(sk.generatePublicKey(), sk),
                    context,
                )
        return ctx.open(context, wrapped.copyOfRange(32, 80))
    }
}

data class Recipient(val sign: ByteArray, val box: ByteArray, val role: Int) {
    val kid = Crypto.hash(box).copyOf(16)
}

data class Directory(
    val since: Long,
    val until: Long,
    val members: List<Recipient>,
    val version: Long,
) {
    fun current(now: Long) = now in since until until

    fun bySigner(pub: ByteArray) = members.singleOrNull { it.sign.contentEquals(pub) }

    companion object {
        fun verify(root: ByteArray, raw: ByteArray): Directory {
            val signed = Cbor.decode(raw)
            signed.exact(0, 1)
            val payload = signed.bytes(0)
            require(
                Crypto.verify(root, Crypto.domain("CR-DIRECTORY-v1", payload), signed.bytes(1, 64))
            )
            val d = Cbor.decode(payload)
            d.exact(0, 1, 2, 3)
            val members =
                d.items(3).map { row ->
                    val r = row.fields()
                    r.exact(0, 1, 2)
                    Recipient(r.bytes(0, 32), r.bytes(1, 32), r.int(2, 0..1))
                }
            require(members.size in 1..3 && members.count { it.role == 0 } == 1)
            require(
                members.distinctBy { it.kid.hex() }.size == members.size &&
                    members.distinctBy { it.sign.hex() }.size == members.size
            )
            require(d.num(1) < d.num(2) && d.num(0) > 0)
            return Directory(d.num(1), d.num(2), members, d.num(0))
        }
    }
}

data class Identity(val signing: ByteArray, val box: ByteArray) {
    val signer
        get() = Crypto.signPublic(signing)

    val encryption
        get() = Crypto.boxPublic(box)

    fun encode() = Cbor.encode(mapOf(0 to signing, 1 to box))

    fun credential(dir: Directory, now: Long): Recipient {
        require(dir.current(now))
        return requireNotNull(dir.bySigner(signer)).also {
            require(it.box.contentEquals(encryption))
        }
    }

    companion object {
        fun new() = Identity(Crypto.random(32), Crypto.random(32))

        fun read(raw: ByteArray) =
            Cbor.decode(raw, 256).let {
                it.exact(0, 1)
                Identity(it.bytes(0, 32), it.bytes(1, 32))
            }
    }
}
