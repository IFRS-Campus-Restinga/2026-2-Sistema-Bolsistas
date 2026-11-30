// Glossário do domínio (#517): explicações curtas exibidas pelo componente <Termo>.
// Os mesmos termos do protótipo.
export const GLOSSARIO = {
  homologacao: {
    termo: 'Homologação',
    def: 'Conferência dos documentos e dos pré-requisitos da inscrição. Só inscrições homologadas seguem para as etapas de avaliação.',
  },
  indeferimento: {
    termo: 'Indeferimento',
    def: 'Recusa da inscrição na homologação, sempre com justificativa. O candidato pode interpor recurso no prazo do edital.',
  },
  recurso: {
    termo: 'Recurso',
    def: 'Pedido de revisão de um indeferimento. O coordenador do projeto julga e pode deferir (homologar a inscrição) ou indeferir.',
  },
  vinculoDireto: {
    termo: 'Vínculo direto',
    def: 'Entrada de um bolsista por convite do coordenador, sem processo seletivo. A documentação é revisada e a área toma ciência.',
  },
  titular: {
    termo: 'Titular',
    def: 'Candidato classificado dentro do número de vagas. É quem pode ser indicado como bolsista.',
  },
  suplente: {
    termo: 'Suplente',
    def: 'Classificado acima da nota mínima, mas fora das vagas. Assume se um titular for desligado.',
  },
  desclassificado: {
    termo: 'Desclassificado',
    def: 'Candidato com nota final abaixo da nota mínima da bolsa.',
  },
  notaFinal: {
    termo: 'Nota final',
    def: 'Média ponderada das notas das etapas, usando o peso de cada etapa.',
  },
  notaMinima: {
    termo: 'Nota mínima',
    def: 'Nota final mínima para o candidato ser classificado como titular ou suplente.',
  },
  BICT: {
    termo: 'BICT',
    def: 'Bolsa de Iniciação Científica: atividades de pesquisa orientadas por um projeto.',
  },
  BIDTI: {
    termo: 'BIDTI',
    def: 'Bolsa de Iniciação ao Desenvolvimento Tecnológico e Inovação: desenvolvimento de produtos, processos ou tecnologias.',
  },
  BAT: { termo: 'BAT', def: 'Bolsa de Apoio Técnico: suporte técnico às atividades do projeto.' },
  indissociavel: {
    termo: 'Indissociável',
    def: 'Bolsa que envolve ensino, pesquisa e extensão ao mesmo tempo. Fica visível para os coordenadores de todas as áreas.',
  },
  cargaHoraria: {
    termo: 'Carga horária',
    def: 'Horas semanais dedicadas à bolsa: 8, 12 ou 16. O valor mensal depende da modalidade e da carga.',
  },
  vigencia: {
    termo: 'Vigência',
    def: 'Período em que a bolsa está ativa e gera pagamentos mensais.',
  },
  termoCompromisso: {
    termo: 'Termo de compromisso',
    def: 'Documento gerado pelo sistema que o bolsista assina e envia. Sem ele os pagamentos não são liberados.',
  },
  termoDesligamento: {
    termo: 'Termo de desligamento',
    def: 'Documento que encerra formalmente o vínculo. Segue o fluxo do termo de compromisso: o bolsista assina e envia, o coordenador do projeto revisa e envia o termo final.',
  },
  relatorioFinal: {
    termo: 'Relatório final',
    def: 'Relatório de atividades que o bolsista envia ao fim da vigência. O coordenador do projeto emite o parecer.',
  },
  parecer: {
    termo: 'Parecer',
    def: 'Avaliação do relatório final pelo coordenador do projeto: aprovado ou reprovado, com justificativa.',
  },
  finalizacao: {
    termo: 'Finalização',
    def: 'Encerramento da bolsa pelo coordenador do projeto, permitido só sem pendências. A coordenação de área toma ciência.',
  },
  ciencia: {
    termo: 'Tomar ciência',
    def: 'Confirmar que você está ciente de uma movimentação. Não aprova nem bloqueia nada; fica registrado.',
  },
  diaLimite: {
    termo: 'Dia-limite',
    def: 'Dia do mês seguinte até o qual o coordenador do projeto deve lançar a frequência do mês anterior.',
  },
  foraDoPrazo: {
    termo: 'Fora do prazo',
    def: 'Frequência lançada depois do dia-limite definido no edital.',
  },
  anoCodigo: {
    termo: 'Ano-código',
    def: 'Identificador do edital no formato AAAA-NNN (ano, hífen e até 3 dígitos).',
  },
  acaoCorretiva: {
    termo: 'Ação corretiva',
    def: 'Intervenção do administrador em dados de outro perfil. Exige justificativa e fica registrada na auditoria.',
  },
  arquivado: {
    termo: 'Arquivado',
    def: 'Edital encerrado que foi tirado das listas. Aparece só ao marcar "Mostrar arquivados".',
  },
  formularioFrequencia: {
    termo: 'Formulário de frequência',
    def: 'Perguntas que a coordenação de área define para o lançamento mensal. As perguntas que decidem o pagamento deixam o mês sem pagamento se a resposta for "Não".',
  },
  bloqueioNovaBolsa: {
    termo: 'Pendências',
    def: 'Bolsa vencida não finalizada, frequência sem lançamento após o prazo, relatório final sem parecer ou não enviado por bolsista desligado e termo de desligamento não finalizado, em qualquer um dos seus projetos, impedem solicitar uma nova bolsa. A coordenação de área pode liberar cada pendência.',
  },
  liberacao: {
    termo: 'Liberação',
    def: 'A coordenação de área resolve uma pendência no lugar de quem deveria agir, com justificativa obrigatória. Fica registrada na auditoria e o coordenador do projeto é avisado.',
  },
}
