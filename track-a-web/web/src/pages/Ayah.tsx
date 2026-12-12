const excerpt =
  'وَمَثَلُ الَّذِينَ يُنفِقُونَ أَمْوَالَهُمُ ابْتِغَاءَ مَرْضَاتِ اللَّهِ وَتَثْبِيتًا مِّنْ أَنفُسِهِمْ كَمَثَلِ جَنَّةٍ بِرَبْوَةٍ أَصَابَهَا وَابِلٌ'

export default function Ayah() {
  return (
    <>
      <div className="verse" lang="ar" dir="rtl">
        <svg viewBox="0 -12 910 80" role="img" aria-label={excerpt} xmlns="http://www.w3.org/2000/svg">
          <text x="50%" y="44" textAnchor="middle" direction="rtl" fill="currentColor" fontSize="28">
            ﴿{excerpt}﴾
          </text>
        </svg>
        <strong>سورة البقرة · ٢٦٥</strong>
      </div>
      <div className="meaning" lang="en" dir="ltr">
        <p>
          And those who spend their wealth to please Allah and strengthen their own faith are like a garden on a hill watered by heavy rain…
        </p>
        <strong>Surah Al-Baqarah · 2:265</strong>
      </div>
    </>
  )
}
