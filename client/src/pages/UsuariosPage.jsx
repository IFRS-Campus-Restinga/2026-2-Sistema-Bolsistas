import { useEffect, useState } from 'react'
import {
  AcoesCell,
  Alert,
  Badge,
  Modal,
  Button,
  FormField,
  TextInput,
  Select,
  FormActions,
  DataTable,
  PageHeader,
  IconPlus,
  Avatar,
  Hint,
  Tabs,
} from '../components'
import { iniciais } from '../utils/iniciais'
import { useConfirm } from '../components/useConfirm'
import { useToast } from '../components/useToast'
import { useAuth } from '../contexts/useAuth'
import {
  deleteEmailCoordenador,
  getEmailsCoordenadores,
  getUsuarios,
  patchEmailCoordenador,
  patchStatusUsuario,
  patchTipoArea,
  postEmailCoordenador,
} from '../api'

const ROLE_LABEL = {
  ADMINISTRADOR: 'Administrador',
  COORDENADOR_AREA: 'Coordenador de Área',
  COORDENADOR_PROJETO: 'Coordenador de Projeto',
  ALUNO: 'Aluno',
}

const TIPO_AREA_OPTIONS = [
  { value: 'ENSINO', label: 'Ensino' },
  { value: 'PESQUISA', label: 'Pesquisa' },
  { value: 'EXTENSAO', label: 'Extensão' },
]

function tipoAreaLabel(value) {
  return TIPO_AREA_OPTIONS.find((opcao) => opcao.value === value)?.label || value
}

function StatusBadge({ ativo }) {
  return <Badge status={ativo ? 'ATIVO' : 'DESLIGADO'} label={ativo ? 'Ativo' : 'Inativo'} />
}

// ─── página principal ─────────────────────────────────────────────────────────

export default function UsuariosPage({ filtroStatus = null }) {
  const confirm = useConfirm()
  const toast = useToast()
  const { me } = useAuth()
  const [aba, setAba] = useState('usuarios')
  const [busca, setBusca] = useState('')
  const [perfil, setPerfil] = useState('')
  const [status, setStatus] = useState(
    filtroStatus === null ? '' : filtroStatus ? 'ativos' : 'inativos'
  )
  // usuários
  const [usuarios, setUsuarios] = useState([])
  const [carregandoUsuarios, setCarregandoUsuarios] = useState(true)
  const [erroUsuarios, setErroUsuarios] = useState(null)

  // modal editar usuário
  const [modalUsuarioAberto, setModalUsuarioAberto] = useState(false)
  const [usuarioSelecionado, setUsuarioSelecionado] = useState(null)
  const [tipoAreaEditado, setTipoAreaEditado] = useState('')
  const [salvandoUsuario, setSalvandoUsuario] = useState(false)
  const [erroSalvarUsuario, setErroSalvarUsuario] = useState(null)

  // e-mails de coordenadores
  const [emails, setEmails] = useState([])
  const [carregandoEmails, setCarregandoEmails] = useState(true)
  const [erroEmails, setErroEmails] = useState(null)

  // modal add/editar e-mail
  const [modalEmailAberto, setModalEmailAberto] = useState(false)
  const [emailSelecionado, setEmailSelecionado] = useState(null) // null = novo
  const [emailEditado, setEmailEditado] = useState('')
  const [tipoAreaEmailEditado, setTipoAreaEmailEditado] = useState('')
  const [salvandoEmail, setSalvandoEmail] = useState(false)
  const [erroSalvarEmail, setErroSalvarEmail] = useState(null)

  useEffect(() => {
    carregarUsuarios()
    carregarEmails()
  }, [])

  function carregarUsuarios() {
    setCarregandoUsuarios(true)
    getUsuarios()
      .then(async (res) => {
        if (!res.ok) throw new Error('Erro ao carregar usuários')
        setUsuarios(await res.json())
      })
      .catch((erro) => setErroUsuarios(erro.message))
      .finally(() => setCarregandoUsuarios(false))
  }

  function carregarEmails() {
    setCarregandoEmails(true)
    getEmailsCoordenadores()
      .then(async (res) => {
        if (!res.ok) throw new Error('Erro ao carregar e-mails')
        setEmails(await res.json())
      })
      .catch((erro) => setErroEmails(erro.message))
      .finally(() => setCarregandoEmails(false))
  }

  // ── modal usuário ──
  const abrirModalUsuario = (usuario) => {
    setUsuarioSelecionado(usuario)
    setTipoAreaEditado(usuario.tipo_area || '')
    setErroSalvarUsuario(null)
    setModalUsuarioAberto(true)
  }

  const fecharModalUsuario = () => {
    setModalUsuarioAberto(false)
    setUsuarioSelecionado(null)
  }

  const alternarStatus = (usuario) => {
    const novoStatus = !usuario.is_active
    confirm({
      title: novoStatus ? 'Ativar usuário' : 'Desativar usuário',
      message: `Deseja ${novoStatus ? 'ativar' : 'desativar'} ${usuario.nome || usuario.email}?`,
      tone: novoStatus ? 'accent' : 'danger',
      confirmLabel: novoStatus ? 'Ativar' : 'Desativar',
      onConfirm: async () => {
        const res = await patchStatusUsuario(usuario.id, novoStatus)
        if (res.ok) {
          const atualizado = await res.json()
          setUsuarios((prev) =>
            prev.map((atual) => (atual.id === atualizado.id ? atualizado : atual))
          )
          toast({
            message: `Usuário ${novoStatus ? 'ativado' : 'desativado'} com sucesso.`,
            tone: 'success',
          })
        } else {
          const body = await res.json().catch(() => null)
          toast({ message: body?.detail || 'Erro ao alterar status do usuário.', tone: 'error' })
        }
      },
    })
  }

  const salvarUsuario = async () => {
    setSalvandoUsuario(true)
    setErroSalvarUsuario(null)
    try {
      const res = await patchTipoArea(usuarioSelecionado.id, tipoAreaEditado)
      if (!res.ok) {
        const body = await res.json().catch(() => null)
        throw new Error(body?.tipo_area?.[0] || body?.detail || 'Erro ao salvar')
      }
      const atualizado = await res.json()
      setUsuarios((prev) => prev.map((atual) => (atual.id === atualizado.id ? atualizado : atual)))
      setEmails((prev) =>
        prev.map((entrada) =>
          entrada.email?.toLowerCase() === usuarioSelecionado.email?.toLowerCase()
            ? { ...entrada, tipo_area: tipoAreaEditado }
            : entrada
        )
      )
      fecharModalUsuario()
      toast({ message: 'Tipo de área atualizado com sucesso.', tone: 'success' })
    } catch (erro) {
      setErroSalvarUsuario(erro.message)
    } finally {
      setSalvandoUsuario(false)
    }
  }

  // ── modal e-mail ──
  const abrirModalNovoEmail = () => {
    setEmailSelecionado(null)
    setEmailEditado('')
    setTipoAreaEmailEditado('')
    setErroSalvarEmail(null)
    setModalEmailAberto(true)
  }

  const abrirModalEditarEmail = (entrada) => {
    setEmailSelecionado(entrada)
    setEmailEditado(entrada.email)
    setTipoAreaEmailEditado(entrada.tipo_area)
    setErroSalvarEmail(null)
    setModalEmailAberto(true)
  }

  const fecharModalEmail = () => {
    setModalEmailAberto(false)
    setEmailSelecionado(null)
  }

  const salvarEmail = async () => {
    setSalvandoEmail(true)
    setErroSalvarEmail(null)
    try {
      const res = emailSelecionado
        ? await patchEmailCoordenador(emailSelecionado.id, emailEditado, tipoAreaEmailEditado)
        : await postEmailCoordenador(emailEditado, tipoAreaEmailEditado)

      if (!res.ok) {
        const body = await res.json().catch(() => null)
        throw new Error(
          body?.email?.[0] || body?.tipo_area?.[0] || body?.detail || 'Erro ao salvar'
        )
      }

      const salvo = await res.json()
      setEmails((prev) =>
        emailSelecionado
          ? prev.map((entrada) => (entrada.id === salvo.id ? salvo : entrada))
          : [...prev, salvo]
      )
      carregarUsuarios()
      fecharModalEmail()
      toast({
        message: emailSelecionado
          ? 'E-mail atualizado com sucesso.'
          : 'E-mail adicionado com sucesso.',
        tone: 'success',
      })
    } catch (erro) {
      setErroSalvarEmail(erro.message)
    } finally {
      setSalvandoEmail(false)
    }
  }

  const removerEmail = (entrada) => {
    confirm({
      title: 'Remover e-mail',
      message: `Remover ${entrada.email} da lista de coordenadores?`,
      tone: 'danger',
      confirmLabel: 'Remover',
      onConfirm: async () => {
        const res = await deleteEmailCoordenador(entrada.id)
        if (res.ok) {
          setEmails((prev) => prev.filter((item) => item.id !== entrada.id))
          carregarUsuarios()
          toast({ message: 'E-mail removido com sucesso.', tone: 'success' })
        } else {
          const body = await res.json().catch(() => null)
          toast({ message: body?.detail || 'Erro ao remover e-mail.', tone: 'error' })
        }
      },
    })
  }

  const termo = busca.trim().toLocaleLowerCase('pt-BR')
  const usuariosFiltrados = usuarios.filter(
    (usuario) =>
      (!termo ||
        `${usuario.nome ?? ''} ${usuario.email ?? ''}`
          .toLocaleLowerCase('pt-BR')
          .includes(termo)) &&
      (!perfil || usuario.role === perfil) &&
      (!status || (status === 'ativos') === usuario.is_active)
  )
  const filtrando = Boolean(busca || perfil || status)

  const rowsUsuarios = usuariosFiltrados.map((usuario) => {
    const voce = usuario.id === me?.id
    return [
      <span key="usuario" className="flex items-center gap-2.5">
        <Avatar initials={iniciais(usuario.nome || usuario.email)} size={28} />
        <span>
          <span className="block font-medium text-gray-900">
            {usuario.nome || '—'}
            {voce && <span className="ml-1.5 text-xs font-normal text-gray-400">(você)</span>}
          </span>
          <span className="text-xs text-gray-500">{usuario.email || '—'}</span>
        </span>
      </span>,
      <span key="perfil">
        {ROLE_LABEL[usuario.role] || usuario.role}
        {usuario.tipo_area && (
          <span className="text-gray-400"> · {tipoAreaLabel(usuario.tipo_area)}</span>
        )}
      </span>,
      <StatusBadge key="status" ativo={usuario.is_active} />,
      <div key="acoes" className="flex justify-end gap-2">
        {usuario.role === 'COORDENADOR_AREA' && (
          <Button size="sm" variant="ghost" onClick={() => abrirModalUsuario(usuario)}>
            Editar área
          </Button>
        )}
        <Button
          size="sm"
          variant={usuario.is_active ? 'outline' : 'primary'}
          disabled={voce}
          title={voce ? 'Você não pode desativar a própria conta.' : undefined}
          onClick={() => alternarStatus(usuario)}
        >
          {usuario.is_active ? 'Desativar' : 'Ativar'}
        </Button>
      </div>,
    ]
  })

  const rowsEmails = emails.map((entrada) => [
    entrada.email,
    tipoAreaLabel(entrada.tipo_area),
    <AcoesCell
      key="acoes"
      acoes={[
        { label: 'Editar', onClick: () => abrirModalEditarEmail(entrada) },
        { label: 'Remover', variant: 'danger', onClick: () => removerEmail(entrada) },
      ]}
    />,
  ])

  return (
    <>
      <PageHeader
        title="Usuários"
        description="Contas sincronizadas com o HUB. Ative, desative e defina e-mails de coordenação de área."
        action={
          aba === 'emails' && (
            <Button variant="primary" onClick={abrirModalNovoEmail}>
              <IconPlus size={14} /> Adicionar e-mail
            </Button>
          )
        }
      />
      <Tabs
        value={aba}
        onChange={setAba}
        tabs={[
          { id: 'usuarios', label: 'Usuários', count: usuarios.length },
          { id: 'emails', label: 'E-mails de coordenação de área', count: emails.length },
        ]}
      />

      {aba === 'usuarios' ? (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <TextInput
              className="w-72!"
              placeholder="Buscar por nome ou e-mail"
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
            />
            <Select className="w-52!" value={perfil} onChange={(e) => setPerfil(e.target.value)}>
              <option value="">Todos os perfis</option>
              {Object.entries(ROLE_LABEL).map(([valor, rotulo]) => (
                <option key={valor} value={valor}>
                  {rotulo}
                </option>
              ))}
            </Select>
            <Select className="w-40!" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">Qualquer status</option>
              <option value="ativos">Ativos</option>
              <option value="inativos">Inativos</option>
            </Select>
            {filtrando && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setBusca('')
                  setPerfil('')
                  setStatus('')
                }}
              >
                Limpar
              </Button>
            )}
          </div>
          {erroUsuarios && <Alert tone="error">{erroUsuarios}</Alert>}
          {!erroUsuarios && (
            <DataTable
              columns={['Usuário', 'Perfil', 'Status', '']}
              rows={rowsUsuarios}
              loading={carregandoUsuarios}
              emptyMessage="Nenhum usuário encontrado com esses filtros."
            />
          )}
        </>
      ) : (
        <>
          <Hint>
            Quem fizer login pelo HUB com um destes e-mails recebe o perfil de Coordenador de Área
            da área indicada.
          </Hint>
          {erroEmails && <Alert tone="error">{erroEmails}</Alert>}
          {!erroEmails && (
            <DataTable
              columns={['E-mail', 'Área', '']}
              rows={rowsEmails}
              loading={carregandoEmails}
              emptyMessage="Nenhum e-mail cadastrado."
            />
          )}
        </>
      )}

      {/* ── Modal editar usuário ── */}
      {modalUsuarioAberto && usuarioSelecionado && (
        <Modal
          onClose={fecharModalUsuario}
          title={`Editar Usuário: ${ROLE_LABEL[usuarioSelecionado.role] || ''}`}
        >
          <FormField label="Nome">
            <TextInput readOnly disabled value={usuarioSelecionado.nome || ''} />
          </FormField>
          <FormField label="E-mail">
            <TextInput readOnly disabled value={usuarioSelecionado.email || ''} />
          </FormField>
          {usuarioSelecionado.role === 'COORDENADOR_AREA' && (
            <FormField label="Tipo de Área">
              <Select
                value={tipoAreaEditado}
                onChange={(evento) => setTipoAreaEditado(evento.target.value)}
              >
                <option value="">Selecione...</option>
                {TIPO_AREA_OPTIONS.map((opcao) => (
                  <option key={opcao.value} value={opcao.value}>
                    {opcao.label}
                  </option>
                ))}
              </Select>
            </FormField>
          )}
          {erroSalvarUsuario && <Alert tone="error">{erroSalvarUsuario}</Alert>}
          <FormActions>
            <Button onClick={fecharModalUsuario}>Cancelar</Button>
            {usuarioSelecionado.role === 'COORDENADOR_AREA' && (
              <Button
                variant="primary"
                onClick={salvarUsuario}
                disabled={!tipoAreaEditado}
                loading={salvandoUsuario}
              >
                Salvar
              </Button>
            )}
          </FormActions>
        </Modal>
      )}

      {modalEmailAberto && (
        <Modal
          onClose={fecharModalEmail}
          title={
            emailSelecionado ? 'Editar E-mail de Coordenador' : 'Adicionar E-mail de Coordenador'
          }
        >
          <FormField label="E-mail">
            <TextInput
              type="email"
              value={emailEditado}
              onChange={(evento) => setEmailEditado(evento.target.value)}
              placeholder="coordenador@ifrs.edu.br"
            />
          </FormField>
          <FormField label="Tipo de Área">
            <Select
              value={tipoAreaEmailEditado}
              onChange={(evento) => setTipoAreaEmailEditado(evento.target.value)}
            >
              <option value="">Selecione...</option>
              {TIPO_AREA_OPTIONS.map((opcao) => (
                <option key={opcao.value} value={opcao.value}>
                  {opcao.label}
                </option>
              ))}
            </Select>
          </FormField>
          {erroSalvarEmail && <Alert tone="error">{erroSalvarEmail}</Alert>}
          <FormActions>
            <Button onClick={fecharModalEmail}>Cancelar</Button>
            <Button
              variant="primary"
              onClick={salvarEmail}
              disabled={!emailEditado || !tipoAreaEmailEditado}
              loading={salvandoEmail}
            >
              Salvar
            </Button>
          </FormActions>
        </Modal>
      )}
    </>
  )
}
