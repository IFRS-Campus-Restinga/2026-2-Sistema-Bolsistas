import { useEffect, useState } from 'react'
import { dadosBancariosFetch } from '../api'
import {
  Alert,
  AutorizacaoDados,
  Button,
  Card,
  Carregando,
  FormField,
  PageHeader,
  SectionTitle,
  TextInput,
  useToast,
} from '../components'
import { menorDeIdadeEm } from '../utils/idade'
import { mensagemDeErro } from '../utils/mensagemDeErro'

const VAZIO = {
  matricula: '',
  cpf: '',
  curso: '',
  periodo: '',
  data_nascimento: '',
  nome_responsavel_legal: '',
}

function paraFormulario(dados) {
  return Object.fromEntries(Object.keys(VAZIO).map((campo) => [campo, dados[campo] ?? '']))
}

/** Erros por campo vindos da API ({ campo: ["mensagem"] }). */
function errosPorCampo(dados) {
  if (!dados || typeof dados !== 'object') return {}
  return Object.fromEntries(
    Object.entries(dados)
      .filter(([campo]) => campo in VAZIO)
      .map(([campo, mensagens]) => [campo, [mensagens].flat().join(' ')])
  )
}

/**
 * Meu cadastro: identificação do aluno, separada da conta bancária. Inclui os dados que o
 * termo de compromisso usa (data de nascimento e, se menor, o responsável legal).
 */
export default function IdentificacaoPage() {
  const toast = useToast()
  const [dados, setDados] = useState(null)
  const [form, setForm] = useState(VAZIO)
  const [erros, setErros] = useState({})
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)
  const [aceite, setAceite] = useState(false)

  useEffect(() => {
    let ativo = true
    dadosBancariosFetch('/identificacao/')
      .then(async (response) => {
        const corpo = await response.json().catch(() => null)
        if (!response.ok) {
          throw new Error(mensagemDeErro(corpo, 'Não foi possível carregar sua identificação.'))
        }
        if (ativo) {
          setDados(corpo)
          setForm(paraFormulario(corpo))
        }
      })
      .catch((e) => {
        if (ativo) setErro(e.message)
      })
    return () => {
      ativo = false
    }
  }, [])

  const menor = menorDeIdadeEm(form.data_nascimento, dados?.hoje)

  function alterar(evento) {
    const { name, value } = evento.target
    setForm((atual) => ({ ...atual, [name]: value }))
    setErros((atual) => ({ ...atual, [name]: undefined }))
  }

  async function salvar(evento) {
    evento.preventDefault()
    setSalvando(true)
    setErro('')
    // Campos vazios opcionais não vão; a data e o período vazios viram nulo.
    const corpo = {
      matricula: form.matricula,
      cpf: form.cpf,
      curso: form.curso,
      periodo: form.periodo === '' ? null : Number(form.periodo),
      nome_responsavel_legal: menor ? form.nome_responsavel_legal : '',
      autoriza_uso_dados: aceite,
    }
    if (form.data_nascimento) corpo.data_nascimento = form.data_nascimento
    try {
      const response = await dadosBancariosFetch('/identificacao/', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(corpo),
      })
      const resposta = await response.json().catch(() => null)
      if (!response.ok) {
        setErros(errosPorCampo(resposta))
        throw new Error(mensagemDeErro(resposta, 'Não foi possível salvar sua identificação.'))
      }
      setDados(resposta)
      setForm(paraFormulario(resposta))
      toast({ message: 'Identificação salva.', tone: 'success' })
    } catch (e) {
      setErro(e.message)
    } finally {
      setSalvando(false)
    }
  }

  const campo = (nome, rotulo, props = {}) => (
    <FormField
      label={rotulo}
      hint={erros[nome] && <span className="text-red-600">{erros[nome]}</span>}
    >
      <TextInput name={nome} value={form[nome]} onChange={alterar} disabled={salvando} {...props} />
    </FormField>
  )

  return (
    <>
      <PageHeader
        title="Identificação"
        description="Seus dados como estudante. Eles aparecem nas inscrições e no termo de compromisso."
      />
      <div className="max-w-xl">
        {dados && !dados.identificacao_completa && (
          <Alert tone="warning">
            Informe matrícula, CPF e curso: sem eles você não pode ser indicado(a) como bolsista.
          </Alert>
        )}
        {erro && <Alert tone="error">{erro}</Alert>}

        {!dados && !erro ? (
          <Carregando texto="Carregando sua identificação..." />
        ) : (
          dados && (
            <form onSubmit={salvar}>
              <Card>
                <SectionTitle title="Dados acadêmicos" />
                <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
                  {campo('matricula', 'Matrícula', {
                    placeholder: 'Ex.: 2026000001',
                    maxLength: 11,
                  })}
                  {campo('cpf', 'CPF', { placeholder: 'Ex.: 000.000.000-00', maxLength: 14 })}
                </div>
                <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-[1fr_8rem]">
                  {campo('curso', 'Curso', {
                    placeholder: 'Ex.: Tecnologia em Análise e Desenvolvimento de Sistemas',
                    maxLength: 150,
                  })}
                  {campo('periodo', 'Período', {
                    type: 'number',
                    min: 1,
                    max: 20,
                    placeholder: 'Ex.: 4',
                  })}
                </div>

                <div className="mt-2 border-t border-gray-100 pt-4">
                  <SectionTitle
                    title="Dados para o termo de compromisso"
                    description="Definem qual modelo de termo você assina. Também podem ser preenchidos em Minha bolsa."
                  />
                </div>
                {campo('data_nascimento', 'Data de nascimento', {
                  type: 'date',
                  max: dados.hoje,
                })}
                {menor &&
                  campo('nome_responsavel_legal', 'Nome do responsável legal', {
                    placeholder: 'Quem assina o termo com você',
                    maxLength: 150,
                  })}

                <AutorizacaoDados
                  autorizadoEm={dados.autorizacao_dados_em}
                  texto={dados.texto_autorizacao_dados}
                  aceite={aceite}
                  onChange={setAceite}
                  disabled={salvando}
                />
                <div className="flex justify-end">
                  <Button
                    type="submit"
                    variant="primary"
                    loading={salvando}
                    disabled={!dados.autorizacao_dados_em && !aceite}
                  >
                    Salvar
                  </Button>
                </div>
              </Card>
            </form>
          )
        )}
      </div>
    </>
  )
}
