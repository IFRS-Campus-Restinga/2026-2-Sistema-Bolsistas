import { useState } from 'react'
import {
  Layout,
  IconUser,
  IconHome,
  IconBank,
  IconMail,
  IconAward,
  IconCalendarCheck,
  IconClipboardCheck,
  IconCompass,
  IconGavel,
} from '../components'

import BolsasDisponiveisPage from './BolsasDisponiveisPage'
import InicioAlunoPage from './InicioAlunoPage'
import MinhasInscricoesPage from './MinhasInscricoesPage'
import MeusRecursosPage from './MeusRecursosPage'
import DadosBancariosPage from './DadosBancariosPage'
import IdentificacaoPage from './IdentificacaoPage'
import ConvitesPage from './ConvitesPage'
import MinhaBolsaPage from './MinhaBolsaPage'
import MinhaFrequenciaPage from './MinhaFrequenciaPage'

const secoes = [
  { items: [{ id: 'dashboard', label: 'Início', icon: <IconHome /> }] },
  {
    title: 'Oportunidades',
    items: [
      { id: 'bolsas', label: 'Bolsas disponíveis', icon: <IconCompass /> },
      { id: 'convites', label: 'Convites', icon: <IconMail /> },
    ],
  },
  {
    title: 'Candidaturas',
    items: [
      { id: 'inscricoes', label: 'Minhas inscrições', icon: <IconClipboardCheck /> },
      { id: 'recursos', label: 'Meus recursos', icon: <IconGavel /> },
    ],
  },
  {
    title: 'Área do bolsista',
    items: [
      { id: 'minha-bolsa', label: 'Minha bolsa', icon: <IconAward /> },
      { id: 'minha-frequencia', label: 'Minha frequência', icon: <IconCalendarCheck /> },
    ],
  },
  {
    // Identificação e conta separadas; as duas liberam a indicação como bolsista.
    title: 'Meu cadastro',
    items: [
      { id: 'identificacao', label: 'Identificação', icon: <IconUser /> },
      { id: 'dados-bancarios', label: 'Dados bancários', icon: <IconBank /> },
    ],
  },
]

export default function AlunoPage({ me, initials, onVoltarHub }) {
  const [active, setActive] = useState('dashboard')
  // Inscrição escolhida em "Interpor recurso": Meus recursos já abre o formulário dela.
  const [recursoPara, setRecursoPara] = useState(null)

  return (
    <Layout
      role="Aluno"
      sections={secoes}
      active={active}
      onNav={setActive}
      onLogout={onVoltarHub}
      campus="Campus Restinga"
      userName={me.nome || '(sem nome)'}
      initials={initials}
      accountItems={[
        {
          id: 'identificacao',
          label: 'Identificação',
          icon: <IconUser />,
          onClick: () => setActive('identificacao'),
        },
        {
          id: 'dados-bancarios',
          label: 'Dados bancários',
          icon: <IconBank />,
          onClick: () => setActive('dados-bancarios'),
        },
      ]}
    >
      {active === 'dashboard' && <InicioAlunoPage nome={me.nome} onNav={setActive} />}

      {active === 'bolsas' && <BolsasDisponiveisPage />}

      {active === 'inscricoes' && (
        <MinhasInscricoesPage
          onNav={setActive}
          onRecurso={(inscricaoId) => {
            setRecursoPara(inscricaoId)
            setActive('recursos')
          }}
        />
      )}
      {active === 'recursos' && (
        <MeusRecursosPage inscricaoInicial={recursoPara} onConsumido={() => setRecursoPara(null)} />
      )}
      {active === 'convites' && <ConvitesPage />}
      {active === 'minha-bolsa' && <MinhaBolsaPage onNav={setActive} />}
      {active === 'minha-frequencia' && <MinhaFrequenciaPage />}
      {active === 'identificacao' && <IdentificacaoPage />}
      {active === 'dados-bancarios' && <DadosBancariosPage onNav={setActive} />}
    </Layout>
  )
}
