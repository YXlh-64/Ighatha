import { useEffect, useState } from 'react'
import {
  ArrowRight,
  Boxes,
  ChevronRight,
  Globe2,
  HandHeart,
  HeartHandshake,
  Languages,
  Menu,
  Radio,
  Siren,
  Smartphone,
  UsersRound,
  Wifi,
  X,
} from 'lucide-react'
import { api } from '../api'
import { ErrorBox, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'

export function Language() {
  const { t, lang, setLang } = useI18n()
  const next = lang === 'ar' ? 'en' : 'ar'
  return (
    <button className="language" lang={next} onClick={() => setLang(next)}>
      <Languages size={19} aria-hidden />
      {t('lang.switch')}
    </button>
  )
}

export function Logo({ dark = false }) {
  const { t } = useI18n()
  return (
    <a href="#/" className="brand">
      <img alt={t('app.name')} src={dark ? '/wabel_dark.png' : '/wabel.png'} />
    </a>
  )
}

export function PublicHeader({ path }: { path: string }) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  return (
    <header className="public-header">
      <div className="wrap">
        <Logo />
        <nav className={open ? 'expanded' : ''} aria-label={t('nav.menu')}>
          {['home', 'about', 'how', 'give'].map((key) => {
            const to = key === 'home' ? '/' : '/' + key
            return (
              <a
                key={to}
                href={'#' + to}
                aria-current={path === to ? 'page' : undefined}
                onClick={() => setOpen(false)}
              >
                {t('nav.' + key)}
              </a>
            )
          })}
        </nav>
        <Language />
        <a className="btn" href="#/login" onClick={() => setOpen(false)}>
          {t('nav.login')}
        </a>
        <button
          className="toggle-nav"
          aria-label={t('nav.menu')}
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {open ? <X /> : <Menu />}
        </button>
      </div>
    </header>
  )
}

const options = [
  { id: 'donate', Icon: Boxes },
  { id: 'volunteer', Icon: HandHeart },
  { id: 'both', Icon: HeartHandshake },
]
type Impact = { associations: number; missions: number; donations: number; demo: boolean }

export function Home({ path }: { path: string }) {
  const { t } = useI18n()
  const impact = useLoad((s) => api.get<Impact>('/impact', undefined, s), [])
  useEffect(() => {
    if (path === '/') window.scrollTo(0, 0)
    else document.getElementById(path.slice(1))?.scrollIntoView()
  }, [path])
  return (
    <div className="home">
      <section className="hero pattern">
        <div className="wrap">
          <div>
            <span className="kicker">{t('site.label')}</span>
            <h1>
              {t('site.head')}
              <br />
              <em>{t('site.emphasis')}</em>
            </h1>
            <p>{t('site.intro')}</p>
            <div className="hero-actions">
              <a className="btn orange" href="#/request">
                <Siren />
                {t('site.request')}
              </a>
              <a className="btn outline" href="#/give">
                <HandHeart />
                {t('site.help')}
              </a>
            </div>
          </div>
          <img className="illustration" src="/volunteers.png" alt="" />
        </div>
      </section>
      <section className="wrap band" id="give">
        <span className="kicker">{t('nav.give')}</span>
        <h2>{t('site.options')}</h2>
        <div className="options">
          {options.map(({ id, Icon }) => (
            <a key={id} className={'option ' + id} href={'#/register?mode=' + id}>
              <Icon size={36} strokeWidth={1.7} />
              <h3>{t('site.' + id)}</h3>
              <p>{t('site.' + id + 'Body')}</p>
              <span>
                {t('site.start')}
                <ArrowRight className="forward" size={20} />
              </span>
            </a>
          ))}
        </div>
      </section>
      <section id="about" className="about">
        <div className="wrap band split">
          <div>
            <span className="kicker">{t('nav.about')}</span>
            <h2>{t('site.about')}</h2>
            <p>{t('site.mission')}</p>
            <a className="btn" href="#/request">
              {t('site.request')}
              <ArrowRight className="forward" />
            </a>
          </div>
          <div id="how">
            <h3>{t('nav.how')}</h3>
            {['ask', 'review', 'deliver'].map((step, i) => (
              <div key={step} className="step">
                <span>{i + 1}</span>
                <div>
                  <strong>{t('site.' + step)}</strong>
                  <p>{t('site.' + step + 'Body')}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>
      <section className="offline pattern dark">
        <div className="wrap band split">
          <div>
            <h2>{t('site.offline')}</h2>
            <p>{t('site.offlineBody')}</p>
          </div>
          <ol className="relay">
            {[Smartphone, Radio, Wifi, UsersRound].map((Icon, i) => (
              <li key={i}>
                <Icon size={29} />
                {t('site.' + ['phone', 'relay', 'gateway', 'team'][i])}
                {i < 3 && <ChevronRight className="forward" size={18} />}
              </li>
            ))}
          </ol>
        </div>
      </section>
      <section className="wrap band impact">
        <h2>{t('site.impact')}</h2>
        <ErrorBox error={impact.error} onRetry={impact.reload} />
        {impact.loading && <Loading />}
        {impact.data && (
          <>
            {impact.data.demo && <small>{t('app.demo')}</small>}
            <dl>
              {(['associations', 'missions', 'donations'] as const).map((k) => (
                <div key={k}>
                  <dt>{t('site.' + k)}</dt>
                  <dd>{impact.data![k]}</dd>
                </div>
              ))}
            </dl>
          </>
        )}
      </section>
      <section className="join pattern">
        <div className="wrap band split">
          <div>
            <h2>{t('site.join')}</h2>
            <p>{t('site.apply')}</p>
          </div>
          <a className="btn" href="#/association">
            {t('org.register')}
            <ArrowRight className="forward" />
          </a>
        </div>
      </section>
    </div>
  )
}

export function Footer() {
  const { t } = useI18n()
  return (
    <footer className="dark pattern">
      <div className="wrap">
        <div className="footer-links">
          <Logo dark />
          <a href="#/about">{t('nav.about')}</a>
          <a href="#/privacy">{t('site.privacy')}</a>
          <a href="https://github.com/YXlh-64/Ighatha/issues" target="_blank" rel="noreferrer">
            {t('site.contact')}
          </a>
          <Language />
        </div>
        <div className="row spread">
          <span>© {t('app.name')}</span>
          <span className="row">
            <Globe2 size={16} />
            {t('site.label')}
          </span>
        </div>
      </div>
    </footer>
  )
}
