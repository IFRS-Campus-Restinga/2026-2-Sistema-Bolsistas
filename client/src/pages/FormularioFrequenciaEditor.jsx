import { useEffect, useRef, useState } from 'react'
import { frequenciasFetch } from '../api'
import {
  Alert,
  Button,
  Card,
  Carregando,
  IconChevronDown,
  IconChevronUp,
  IconDownload,
  IconPaperclip,
  IconPlus,
  IconTrash,
  IconUpload,
  SectionTitle,
  Select,
  Termo,
  TextInput,
  useConfirm,
  useToast,
} from '../components'
import { formatarDataHora } from '../utils/dataHora'
import { baixarArquivo } from '../utils/documentos'
import { mensagemDeErro } from '../utils/mensagemDeErro'

const TIPOS = [
  ['SIM_NAO', 'Sim ou não'],
  ['TEXTO', 'Texto'],
  ['ESCOLHA', 'Múltipla escolha'],
]

const conteudo = (formulario) =>
  JSON.stringify([formulario.perguntas, formulario.documento_obrigatorio])

function limpar(perguntas) {
  return perguntas.map((pergunta) => ({
    ...pergunta,
    texto: pergunta.texto.trim(),
    opcoes: pergunta.tipo === 'ESCOLHA' ? pergunta.opcoes.map((o) => o.trim()).filter(Boolean) : [],
  }))
}

/**
 * Editor do formulário de frequência da área (#574): as perguntas que os coordenadores de
 * projeto respondem no lançamento mensal, o documento modelo e a regra do pagamento.
 */
export default function FormularioFrequenciaEditor() {
  const confirmar = useConfirm()
  const toast = useToast()
  const entrada = useRef(null)
  const [salvo, setSalvo] = useState(null)
  const [form, setForm] = useState(null)
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)
  const [enviandoModelo, setEnviandoModelo] = useState(false)

  useEffect(() => {
    let ativo = true
    frequenciasFetch('/formulario/')
      .then(async (response) => {
        const dados = await response.json().catch(() => null)
        if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível carregar.'))
        if (ativo) {
          setSalvo(dados)
          setForm(dados)
        }
      })
      .catch((e) => ativo && setErro(e.message))
    return () => {
      ativo = false
    }
  }, [])

  if (!form) return erro ? <Alert tone="error">{erro}</Alert> : <Carregando />

  const alterado = conteudo(form) !== conteudo(salvo)
  const decidem = form.perguntas.filter((pergunta) => pergunta.decide_pagamento).length
  const invalido =
    form.perguntas.length === 0 ||
    decidem === 0 ||
    form.perguntas.some(
      (pergunta) =>
        !pergunta.texto.trim() ||
        (pergunta.tipo === 'ESCOLHA' && pergunta.opcoes.filter((o) => o.trim()).length < 2)
    )

  const alterar = (mudanca) => setForm((atual) => ({ ...atual, ...mudanca }))
  const alterarPergunta = (id, mudanca) =>
    alterar({
      perguntas: form.perguntas.map((pergunta) => {
        if (pergunta.id !== id) return pergunta
        const nova = { ...pergunta, ...mudanca }
        // Só sim ou não decide o pagamento; e quem decide é sempre obrigatória.
        if (nova.tipo !== 'SIM_NAO') nova.decide_pagamento = false
        if (nova.decide_pagamento) nova.obrigatoria = true
        return nova
      }),
    })
  const mover = (indice, direcao) => {
    const perguntas = [...form.perguntas]
    ;[perguntas[indice], perguntas[indice + direcao]] = [
      perguntas[indice + direcao],
      perguntas[indice],
    ]
    alterar({ perguntas })
  }
  const adicionar = () =>
    alterar({
      perguntas: [
        ...form.perguntas,
        {
          id: `p${Date.now().toString(36)}`,
          texto: '',
          tipo: 'SIM_NAO',
          opcoes: [],
          obrigatoria: true,
          decide_pagamento: false,
        },
      ],
    })

  async function salvar() {
    setSalvando(true)
    setErro('')
    try {
      const response = await frequenciasFetch('/formulario/', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          perguntas: limpar(form.perguntas),
          documento_obrigatorio: form.documento_obrigatorio,
        }),
      })
      const dados = await response.json().catch(() => null)
      if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível salvar.'))
      setSalvo(dados)
      setForm(dados)
      toast({ message: 'Formulário salvo. Vale para os próximos lançamentos.', tone: 'success' })
    } catch (e) {
      setErro(e.message)
    } finally {
      setSalvando(false)
    }
  }

  // O modelo é enviado e removido na hora; as perguntas em edição continuam como estão.
  function aplicarModelo(dados) {
    setSalvo(dados)
    setForm((atual) => ({
      ...atual,
      modelo: dados.modelo,
      documento_obrigatorio: dados.modelo ? atual.documento_obrigatorio : false,
    }))
  }

  async function enviarModelo(arquivo) {
    if (!arquivo) return
    setEnviandoModelo(true)
    setErro('')
    try {
      const corpo = new FormData()
      corpo.append('arquivo', arquivo)
      const response = await frequenciasFetch('/formulario/modelo/', {
        method: 'POST',
        body: corpo,
      })
      const dados = await response.json().catch(() => null)
      if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível enviar.'))
      aplicarModelo(dados)
      toast({ message: 'Documento modelo enviado.', tone: 'success' })
    } catch (e) {
      setErro(e.message)
    } finally {
      setEnviandoModelo(false)
      if (entrada.current) entrada.current.value = ''
    }
  }

  function removerModelo() {
    confirmar({
      title: 'Remover o documento modelo?',
      message: 'Os próximos lançamentos não terão documento para anexar.',
      confirmLabel: 'Remover',
      tone: 'danger',
      onConfirm: async () => {
        const response = await frequenciasFetch('/formulario/modelo/', { method: 'DELETE' })
        const dados = await response.json().catch(() => null)
        if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível remover.'))
        aplicarModelo(dados)
        toast({ message: 'Documento modelo removido.', tone: 'success' })
      },
    })
  }

  return (
    <>
      {erro && <Alert tone="error">{erro}</Alert>}
      <div className="grid gap-4 lg:grid-cols-[1fr_300px]">
        <Card>
          <SectionTitle
            title={`Perguntas · ${form.area_display}`}
            description={
              <>
                Usadas pelos coordenadores de projeto no lançamento mensal de todos os projetos da
                área. <Termo id="formularioFrequencia">Como funciona?</Termo>
              </>
            }
          />
          <ol className="m-0 list-none space-y-3 p-0">
            {form.perguntas.map((pergunta, indice) => (
              <li key={pergunta.id} className="rounded-lg border border-gray-200 p-3">
                <div className="flex items-start gap-2">
                  <span className="mt-2.5 w-5 shrink-0 text-xs font-semibold text-gray-400 tabular-nums">
                    {indice + 1}.
                  </span>
                  <div className="min-w-0 flex-1 space-y-2">
                    <TextInput
                      aria-label={`Pergunta ${indice + 1}`}
                      value={pergunta.texto}
                      maxLength={500}
                      placeholder="Escreva a pergunta"
                      onChange={(e) => alterarPergunta(pergunta.id, { texto: e.target.value })}
                    />
                    <div className="flex flex-wrap items-center gap-3 text-[13px] text-gray-600">
                      <Select
                        aria-label="Tipo de resposta"
                        value={pergunta.tipo}
                        className="h-8! w-auto!"
                        onChange={(e) => alterarPergunta(pergunta.id, { tipo: e.target.value })}
                      >
                        {TIPOS.map(([id, rotulo]) => (
                          <option key={id} value={id}>
                            {rotulo}
                          </option>
                        ))}
                      </Select>
                      <label className="flex cursor-pointer items-center gap-1.5">
                        <input
                          type="checkbox"
                          checked={pergunta.obrigatoria}
                          disabled={pergunta.decide_pagamento}
                          onChange={(e) =>
                            alterarPergunta(pergunta.id, { obrigatoria: e.target.checked })
                          }
                          className="accent-[var(--color-if-green)]"
                        />
                        Obrigatória
                      </label>
                      {pergunta.tipo === 'SIM_NAO' && (
                        <label className="flex cursor-pointer items-center gap-1.5">
                          <input
                            type="checkbox"
                            checked={pergunta.decide_pagamento}
                            onChange={(e) =>
                              alterarPergunta(pergunta.id, { decide_pagamento: e.target.checked })
                            }
                            className="accent-[var(--color-if-green)]"
                          />
                          Decide o pagamento
                        </label>
                      )}
                    </div>
                    {pergunta.tipo === 'ESCOLHA' && (
                      <TextInput
                        aria-label="Opções"
                        value={pergunta.opcoes.join(', ')}
                        placeholder="Opções separadas por vírgula"
                        onChange={(e) =>
                          alterarPergunta(pergunta.id, {
                            opcoes: e.target.value.split(',').map((o) => o.trimStart()),
                          })
                        }
                      />
                    )}
                  </div>
                  <div className="flex shrink-0 flex-col">
                    <Button
                      size="sm"
                      variant="ghost"
                      title="Subir"
                      disabled={indice === 0}
                      onClick={() => mover(indice, -1)}
                    >
                      <IconChevronUp size={14} />
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      title="Descer"
                      disabled={indice === form.perguntas.length - 1}
                      onClick={() => mover(indice, 1)}
                    >
                      <IconChevronDown size={14} />
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      title="Remover pergunta"
                      onClick={() =>
                        alterar({
                          perguntas: form.perguntas.filter((item) => item.id !== pergunta.id),
                        })
                      }
                    >
                      <IconTrash size={14} />
                    </Button>
                  </div>
                </div>
              </li>
            ))}
          </ol>
          <Button size="sm" className="mt-3" onClick={adicionar}>
            <IconPlus size={14} /> Adicionar pergunta
          </Button>
          {decidem === 0 && (
            <p className="mt-3 text-xs text-red-600">
              Marque ao menos uma pergunta de sim ou não que decide o pagamento.
            </p>
          )}
        </Card>

        <div className="space-y-4">
          <Card>
            <SectionTitle
              title="Documento da área"
              description="Opcional. O coordenador baixa o modelo, preenche e anexa no lançamento."
            />
            <input
              ref={entrada}
              type="file"
              accept=".pdf,.doc,.docx,.odt"
              className="hidden"
              onChange={(e) => enviarModelo(e.target.files?.[0] ?? null)}
            />
            {form.modelo ? (
              <div className="mb-3 flex items-center justify-between gap-2 rounded-controle border border-gray-200 bg-gray-50 py-1.5 pr-1.5 pl-3">
                <span className="flex min-w-0 items-center gap-2 text-sm text-gray-700">
                  <IconPaperclip size={15} className="shrink-0 text-gray-400" />
                  <span className="truncate">{form.modelo.nome}</span>
                </span>
                <span className="flex shrink-0 items-center">
                  <Button
                    size="sm"
                    variant="ghost"
                    title="Baixar modelo"
                    onClick={() =>
                      baixarArquivo(form.modelo.url, form.modelo.nome).catch((e) =>
                        setErro(e.message)
                      )
                    }
                  >
                    <IconDownload size={14} />
                  </Button>
                  <Button size="sm" variant="ghost" title="Remover modelo" onClick={removerModelo}>
                    <IconTrash size={14} />
                  </Button>
                </span>
              </div>
            ) : null}
            <Button
              size="sm"
              className="mb-3"
              loading={enviandoModelo}
              onClick={() => entrada.current?.click()}
            >
              <IconUpload size={14} /> {form.modelo ? 'Substituir modelo' : 'Enviar modelo'}
            </Button>
            <label
              className={`flex items-center gap-2 text-[13px] ${form.modelo ? 'cursor-pointer text-gray-700' : 'text-gray-400'}`}
            >
              <input
                type="checkbox"
                disabled={!form.modelo}
                checked={form.documento_obrigatorio}
                onChange={(e) => alterar({ documento_obrigatorio: e.target.checked })}
                className="accent-[var(--color-if-green)]"
              />
              Anexo obrigatório no lançamento
            </label>
          </Card>

          <Card>
            <SectionTitle title="Regra do pagamento" />
            <p className="text-[13px] text-gray-600">
              {decidem} {decidem === 1 ? 'pergunta decide' : 'perguntas decidem'} o pagamento:
              qualquer “Não” deixa o mês como não cumprido, sem pagamento, e exige justificativa.
            </p>
            <p className="mt-2 text-xs text-gray-500">
              As mudanças valem para os próximos lançamentos. Comprovantes já emitidos guardam as
              perguntas da época.
            </p>
            {salvo.atualizado_por && (
              <p className="mt-2 text-xs text-gray-400">
                Atualizado por {salvo.atualizado_por} em {formatarDataHora(salvo.atualizado_em)}
              </p>
            )}
            <div className="mt-4 flex items-center gap-2">
              <Button
                variant="primary"
                disabled={!alterado || invalido}
                loading={salvando}
                onClick={salvar}
              >
                Salvar formulário
              </Button>
              {alterado && (
                <Button variant="ghost" disabled={salvando} onClick={() => setForm(salvo)}>
                  Descartar
                </Button>
              )}
            </div>
          </Card>
        </div>
      </div>
    </>
  )
}
