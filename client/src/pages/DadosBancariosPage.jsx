import { useEffect, useState } from 'react'
import { dadosBancariosFetch } from '../api'
import {
  Alert,
  Button,
  Card,
  Carregando,
  FileField,
  FormField,
  PageHeader,
  SectionTitle,
  TextInput,
  useVisualizador,
} from '../components'

function mensagemErro(dados, mensagemPadrao) {
  if (dados?.detail) return dados.detail

  const mensagens = Object.values(dados || {})
    .flat()
    .filter((item) => typeof item === 'string')

  return mensagens.join(' ') || mensagemPadrao
}

export default function DadosBancariosPage() {
  const [form, setForm] = useState({
    matricula: '',
    curso: '',
    periodo: '',
    cpf: '',
    banco: '',
    agencia: '',
    conta: '',
  })
  const [comprovante, setComprovante] = useState(null)
  const [comprovanteUrl, setComprovanteUrl] = useState(null)
  const [cadastroCompleto, setCadastroCompleto] = useState(false)
  const [cadastroExistente, setCadastroExistente] = useState(false)
  const [carregando, setCarregando] = useState(true)
  const [salvando, setSalvando] = useState(false)
  const [erro, setErro] = useState('')
  const [sucesso, setSucesso] = useState('')
  const [removido, setRemovido] = useState(false)
  const [visualizar, visualizador] = useVisualizador()

  useEffect(() => {
    let ativo = true

    async function carregar() {
      try {
        const response = await dadosBancariosFetch('/')
        const dados = await response.json().catch(() => ({}))

        if (!response.ok) {
          throw new Error(mensagemErro(dados, 'Não foi possível carregar os dados bancários.'))
        }

        if (!ativo) return

        setForm({
          matricula: dados.matricula || '',
          curso: dados.curso || '',
          periodo: dados.periodo ?? '',
          cpf: dados.cpf || '',
          banco: dados.banco || '',
          agencia: dados.agencia || '',
          conta: dados.conta || '',
        })
        setComprovanteUrl(dados.comprovante_url)
        setCadastroCompleto(dados.cadastro_completo)
        setCadastroExistente(Boolean(dados.id))
      } catch (error) {
        if (ativo) setErro(error.message)
      } finally {
        if (ativo) setCarregando(false)
      }
    }

    carregar()

    return () => {
      ativo = false
    }
  }, [])

  function atualizarCampo(event) {
    const { name, value } = event.target

    setForm((atual) => ({
      ...atual,
      [name]: value,
    }))
    setErro('')
    setSucesso('')
  }

  async function salvar(event) {
    event.preventDefault()
    setSalvando(true)
    setErro('')
    setSucesso('')

    if (!comprovante && (!comprovanteUrl || removido)) {
      setErro('Envie um comprovante bancário.')
      setSalvando(false)
      return
    }

    try {
      const body = new FormData()
      body.append('matricula', form.matricula)
      body.append('curso', form.curso)
      body.append('periodo', form.periodo ?? '')
      body.append('cpf', form.cpf)
      body.append('banco', form.banco)
      body.append('agencia', form.agencia)
      body.append('conta', form.conta)

      if (comprovante) {
        body.append('comprovante', comprovante)
      }

      const response = await dadosBancariosFetch('/', {
        method: 'PUT',
        body,
      })
      const dados = await response.json().catch(() => ({}))

      if (!response.ok) {
        throw new Error(mensagemErro(dados, 'Não foi possível salvar os dados bancários.'))
      }

      setForm({
        matricula: dados.matricula,
        curso: dados.curso,
        periodo: dados.periodo ?? '',
        cpf: dados.cpf,
        banco: dados.banco,
        agencia: dados.agencia,
        conta: dados.conta,
      })
      setComprovante(null)
      setRemovido(false)
      setComprovanteUrl(dados.comprovante_url)
      setCadastroCompleto(dados.cadastro_completo)
      setCadastroExistente(true)
      setSucesso(`Dados bancários ${cadastroExistente ? 'atualizados' : 'salvos'} com sucesso.`)
    } catch (error) {
      setErro(error.message)
    } finally {
      setSalvando(false)
    }
  }

  // O comprovante já enviado aparece no campo até o bolsista trocar ou remover.
  const nomeDoArquivo =
    comprovante?.name || (comprovanteUrl && !removido ? 'Comprovante enviado' : '')

  function visualizarComprovante() {
    visualizar({
      label: 'Comprovante bancário',
      fileName: comprovante?.name || 'comprovante bancário',
      url: comprovante ? URL.createObjectURL(comprovante) : comprovanteUrl,
    })
  }

  return (
    <>
      <PageHeader
        title="Dados bancários"
        description="A conta deve estar no seu nome (CPF do bolsista)."
      />

      <div className="max-w-xl">
        {!cadastroCompleto && !carregando && (
          <Alert tone="warning">
            Complete o cadastro para poder ser indicado(a) como bolsista: matrícula, curso, CPF,
            banco, agência, conta e comprovante.
          </Alert>
        )}
        {erro && <Alert tone="error">{erro}</Alert>}
        {sucesso && <Alert tone="success">{sucesso}</Alert>}

        {carregando ? (
          <Carregando texto="Carregando dados bancários..." />
        ) : (
          <form onSubmit={salvar}>
            <Card>
              <SectionTitle title="Identificação" />
              <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
                <FormField label="Matrícula">
                  <TextInput
                    name="matricula"
                    value={form.matricula}
                    placeholder="Ex.: 2026000001"
                    onChange={atualizarCampo}
                    disabled={salvando}
                    maxLength={11}
                    required
                  />
                </FormField>
                <FormField label="CPF">
                  <TextInput
                    name="cpf"
                    value={form.cpf}
                    placeholder="Ex.: 000.000.000-00"
                    onChange={atualizarCampo}
                    disabled={salvando}
                    maxLength={14}
                    required
                  />
                </FormField>
              </div>
              <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-[1fr_8rem]">
                <FormField label="Curso">
                  <TextInput
                    name="curso"
                    value={form.curso}
                    placeholder="Ex.: Engenharia de Software"
                    onChange={atualizarCampo}
                    disabled={salvando}
                    maxLength={150}
                    required
                  />
                </FormField>
                <FormField label="Período">
                  <TextInput
                    name="periodo"
                    type="number"
                    min={1}
                    max={20}
                    value={form.periodo}
                    placeholder="Ex.: 4"
                    onChange={atualizarCampo}
                    disabled={salvando}
                  />
                </FormField>
              </div>

              <div className="mt-2 border-t border-gray-100 pt-4">
                <SectionTitle title="Conta bancária" />
              </div>
              <FormField label="Banco">
                <TextInput
                  name="banco"
                  value={form.banco}
                  placeholder="Ex.: Banco do Brasil"
                  onChange={atualizarCampo}
                  disabled={salvando}
                  required
                />
              </FormField>
              <div className="grid grid-cols-2 gap-x-4">
                <FormField label="Agência">
                  <TextInput
                    name="agencia"
                    value={form.agencia}
                    placeholder="Ex.: 1234-5"
                    onChange={atualizarCampo}
                    disabled={salvando}
                    required
                    pattern="[0-9]+(-[0-9Xx])?"
                    title="Use somente números e, se necessário, hífen antes do dígito."
                  />
                </FormField>
                <FormField label="Conta corrente">
                  <TextInput
                    name="conta"
                    value={form.conta}
                    placeholder="Ex.: 67890-1"
                    onChange={atualizarCampo}
                    disabled={salvando}
                    required
                    pattern="[0-9]+(-[0-9Xx])?"
                    title="Use somente números e, se necessário, hífen antes do dígito."
                  />
                </FormField>
              </div>
              <FormField
                label="Comprovante bancário"
                hint="Extrato ou cartão com nome, agência e conta visíveis (PDF ou imagem)."
              >
                <FileField
                  value={nomeDoArquivo}
                  onChange={(arquivo) => {
                    setComprovante(arquivo)
                    if (!arquivo) setRemovido(true)
                    setErro('')
                    setSucesso('')
                  }}
                  accept=".pdf,.jpg,.jpeg,.png"
                  disabled={salvando}
                  onPreview={nomeDoArquivo ? visualizarComprovante : undefined}
                />
              </FormField>
              <div className="flex justify-end">
                <Button type="submit" variant="primary" loading={salvando}>
                  {cadastroExistente ? 'Salvar alterações' : 'Salvar'}
                </Button>
              </div>
            </Card>
          </form>
        )}
        <p className="mt-3 text-xs text-gray-500">
          Estes dados são obrigatórios antes que o coordenador de projeto possa indicar você como
          bolsista, e a conta precisa ser de sua titularidade.
        </p>
      </div>
      {visualizador}
    </>
  )
}
