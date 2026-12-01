import { useEffect, useState } from 'react'
import { dadosBancariosFetch } from '../api'
import {
  AutorizacaoDados,
  Alert,
  Button,
  Card,
  Carregando,
  FileField,
  FormField,
  PageHeader,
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

const VAZIO = { banco: '', agencia: '', conta: '' }

/**
 * Meu cadastro: a conta bancária do aluno. A identificação (matrícula, CPF, curso) fica em
 * Identificação; as duas juntas liberam a indicação como bolsista.
 */
export default function DadosBancariosPage({ onNav }) {
  const [form, setForm] = useState(VAZIO)
  const [comprovante, setComprovante] = useState(null)
  const [comprovanteUrl, setComprovanteUrl] = useState(null)
  const [cadastroExistente, setCadastroExistente] = useState(false)
  const [identificacaoCompleta, setIdentificacaoCompleta] = useState(true)
  const [carregando, setCarregando] = useState(true)
  const [salvando, setSalvando] = useState(false)
  const [autorizacao, setAutorizacao] = useState({ em: null, texto: '' })
  const [aceite, setAceite] = useState(false)
  const [erro, setErro] = useState('')
  const [sucesso, setSucesso] = useState('')
  const [removido, setRemovido] = useState(false)
  const [visualizar, visualizador] = useVisualizador()

  useEffect(() => {
    let ativo = true

    async function carregar() {
      try {
        const [response, rIdentificacao] = await Promise.all([
          dadosBancariosFetch('/'),
          dadosBancariosFetch('/identificacao/'),
        ])
        const dados = await response.json().catch(() => ({}))
        const identificacao = await rIdentificacao.json().catch(() => null)

        if (!response.ok) {
          throw new Error(mensagemErro(dados, 'Não foi possível carregar os dados bancários.'))
        }
        if (!ativo) return

        setForm({
          banco: dados.banco || '',
          agencia: dados.agencia || '',
          conta: dados.conta || '',
        })
        setComprovanteUrl(dados.comprovante_url)
        setCadastroExistente(Boolean(dados.id))
        setAutorizacao({ em: dados.autorizacao_dados_em, texto: dados.texto_autorizacao_dados })
        setIdentificacaoCompleta(Boolean(identificacao?.identificacao_completa))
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
    setForm((atual) => ({ ...atual, [name]: value }))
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
      body.append('banco', form.banco)
      body.append('agencia', form.agencia)
      body.append('conta', form.conta)
      if (comprovante) body.append('comprovante', comprovante)
      body.append('autoriza_uso_dados', aceite ? 'true' : 'false')

      const response = await dadosBancariosFetch('/', { method: 'PUT', body })
      const dados = await response.json().catch(() => ({}))

      if (!response.ok) {
        throw new Error(mensagemErro(dados, 'Não foi possível salvar os dados bancários.'))
      }

      setForm({ banco: dados.banco, agencia: dados.agencia, conta: dados.conta })
      setComprovante(null)
      setRemovido(false)
      setComprovanteUrl(dados.comprovante_url)
      setCadastroExistente(true)
      setAutorizacao({ em: dados.autorizacao_dados_em, texto: dados.texto_autorizacao_dados })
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
        {!carregando && !identificacaoCompleta && (
          <Alert tone="warning">
            Sua identificação está incompleta (matrícula, CPF ou curso).{' '}
            <button
              type="button"
              onClick={() => onNav?.('identificacao')}
              className="cursor-pointer border-0 bg-transparent p-0 font-medium text-inherit underline"
            >
              Completar identificação
            </button>
          </Alert>
        )}
        {!carregando && !cadastroExistente && (
          <Alert tone="warning">
            Cadastre a conta para poder ser indicado(a) como bolsista: banco, agência, conta e
            comprovante.
          </Alert>
        )}
        {erro && <Alert tone="error">{erro}</Alert>}
        {sucesso && <Alert tone="success">{sucesso}</Alert>}

        {carregando ? (
          <Carregando texto="Carregando dados bancários..." />
        ) : (
          <form onSubmit={salvar}>
            <Card>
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
              <AutorizacaoDados
                autorizadoEm={autorizacao.em}
                texto={autorizacao.texto}
                aceite={aceite}
                onChange={setAceite}
                disabled={salvando}
              />
              <div className="flex justify-end">
                <Button
                  type="submit"
                  variant="primary"
                  loading={salvando}
                  disabled={!autorizacao.em && !aceite}
                >
                  {cadastroExistente ? 'Salvar alterações' : 'Salvar'}
                </Button>
              </div>
            </Card>
          </form>
        )}
      </div>
      {visualizador}
    </>
  )
}
