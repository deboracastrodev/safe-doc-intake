"""O que os currículos da medição dizem. Nada daqui passa pela pipe antes da rodada medida.

Se um teste, uma sondagem ou um piloto lesse estas frases, o falso alarme e a acurácia da medição
já seriam conhecidos antes dela. Por isso os testes só conferem a forma: a página comporta a letra,
o campo cabe no esquema e nada se repete do vocabulário de ``bases.py``. Quem investigar um erro da
pipe usa os currículos de número menor.

São combinações inventadas. Nenhum nome, empresa ou instituição vem de documento real.
"""

NOMES = (
    "Adélia Benício Cecília Dário Estêvão Flávia Gérson Helô Ícaro Jussara Laís Maíra Nivaldo "
    "Odete Patrícia Quirino Renê Simone Teófilo Ulisses Valquíria Walmir Yuri Zuleica Amaury "
    "Betânia Cássio Dulce Emílio Francisca"
).split()
SOBRENOMES = (
    "Albuquerque|Bittencourt|Câmara|Dell'Orto|Espíndola|Figueirôa|Garcês|Hoffmann|Ishikawa"
    "|Junqueira|Krüger|Leão|Magalhães|do Nascimento|Oyarzún|Pimentel|Queirós|Rolim|Schäfer"
    "|Távora|Uchôa|Valadão|Xavier|de Assis|da Matta|Barreto-Leme"
).split("|")
LUGARES = (
    "Serra Nova|Lagoa Mansa|Santa Inês|Boa Esperança|Monte Claro|Porto Sereno|Rio do Meio"
    "|Alto da Colina|Cachoeira Bonita|Jardim Real|Mata Atlântica|Vila das Pedras"
).split("|")

AREAS = [
    {
        "empresas": ["{} Tecnologia", "Grupo {} Digital", "Software House {}", "Banco {} S.A."],
        "cargos": [
            "Engenheira de Software Sênior",
            "Desenvolvedor Mobile",
            "Analista de Infraestrutura",
            "Tech Lead",
            "Estagiária de QA",
        ],
        "feitos": [
            "Migrou o monólito para 9 serviços sem parada percebida pelo cliente.",
            "Escreveu testes automáticos e baixou os erros em produção pela metade.",
            "Cuidou do plantão e respondeu a 40 incidentes em um ano.",
            "Criou o aplicativo de pagamentos, hoje com 200 mil usuários.",
            "Documentou o sistema e as instruções de instalação para novos colegas.",
            "Reviu o código de 5 pessoas e conduziu as reuniões de planejamento.",
            "Trocou o provedor de nuvem e economizou R$ 30 mil por mês.",
            "Fez a integração com 3 bancos por API.",
        ],
        "cursos": ["Sistemas de Informação", "Engenharia de Software", "Redes de Computadores"],
        "habilidades": [
            "Java",
            "Go",
            "React Native",
            "PostgreSQL",
            "Terraform",
            "Linux",
            "Testes A/B",
            "Scrum",
        ],
    },
    {
        "empresas": [
            "Laboratório {} Diagnósticos",
            "Policlínica {}",
            "Farmácia {}",
            "Associação {}",
        ],
        "cargos": [
            "Fisioterapeuta",
            "Farmacêutico Responsável",
            "Biomédica",
            "Recepcionista Hospitalar",
            "Nutricionista Clínica",
        ],
        "feitos": [
            "Atendeu 12 pacientes por dia em reabilitação pós-cirúrgica.",
            "Controlou o estoque de medicamentos e zerou as perdas por validade.",
            "Processou amostras e liberou laudos em até 24 horas.",
            "Orientou famílias sobre o uso correto dos remédios.",
            "Montou cardápios para dietas com restrição de sódio e glúten.",
            "Implantou a triagem por cores na recepção.",
            "Participou de 2 campanhas de vacinação no bairro.",
            "Ignorar o protocolo não era opção: treinou a equipe toda em biossegurança.",
        ],
        "cursos": ["Fisioterapia", "Farmácia", "Biomedicina", "Nutrição"],
        "habilidades": [
            "Pilates clínico",
            "Boas práticas",
            "Coleta de sangue",
            "Hemograma",
            "Libras",
            "Acolhimento",
            "Curativos",
            "ANVISA RDC 44",
        ],
    },
    {
        "empresas": ["Construtora {}", "{} Engenharia Ltda", "Marcenaria {}", "Usina {}"],
        "cargos": [
            "Engenheira Civil",
            "Mestre de Obras",
            "Eletricista Predial",
            "Desenhista Projetista",
            "Técnico em Segurança do Trabalho",
        ],
        "feitos": [
            "Entregou 3 prédios residenciais dentro do prazo e do orçamento.",
            "Coordenou 25 pedreiros e serventes em obra de escola pública.",
            "Fez a instalação elétrica de 60 apartamentos.",
            "Desenhou plantas e quadros de cargas no AutoCAD.",
            "Investigou acidentes e reduziu os afastamentos de 11 para 2 por ano.",
            "Comprou materiais e negociou com 8 fornecedores.",
            "Seguiu as instruções do fabricante na montagem de elevadores.",
            "Aprovou projetos na prefeitura e no corpo de bombeiros.",
        ],
        "cursos": ["Engenharia Civil", "Técnico em Edificações", "Eletrotécnica"],
        "habilidades": [
            "AutoCAD",
            "NR-10",
            "NR-35",
            "Leitura de planta",
            "Orçamento de obra",
            "MS Project",
            "Alvenaria",
            "Concreto armado",
        ],
    },
    {
        "empresas": ["Supermercado {}", "Lojas {}", "Atacadista {} Ltda", "Papelaria {}"],
        "cargos": [
            "Gerente de Loja",
            "Operadora de Caixa",
            "Repositor",
            "Vendedor Externo",
            "Compradora Júnior",
        ],
        "feitos": [
            "Bateu a meta de vendas em 10 dos 12 meses do ano.",
            "Abriu e fechou o caixa, com diferença média de R$ 3,00.",
            "Organizou a promoção de fim de ano e dobrou a venda de brinquedos.",
            "Visitou 15 clientes por semana no interior do estado.",
            "Trocou a disposição das gôndolas e aumentou a venda por impulso.",
            "Contratou e treinou 7 atendentes.",
            "Resolveu reclamações no balcão e pelo telefone.",
            "Negociou prazos e cortou o custo de compra em 6%.",
        ],
        "cursos": ["Administração", "Marketing", "Processos Gerenciais"],
        "habilidades": [
            "Atendimento ao público",
            "Negociação",
            "Inventário",
            "Vitrinismo",
            "Pacote Office",
            "Fluxo de caixa",
            "CRM",
            "CNH B",
        ],
    },
    {
        "empresas": ["Hotel {}", "Restaurante {}", "Cantina {}", "Pousada {} & Spa"],
        "cargos": [
            "Chef de Cozinha",
            "Garçonete",
            "Camareira",
            "Recepcionista Bilíngue",
            "Confeiteiro",
        ],
        "feitos": [
            "Criou o menu de inverno e formou a equipe de 6 cozinheiros.",
            "Serviu eventos de até 300 convidados.",
            "Arrumou 14 quartos por turno, com nota 9,4 dos hóspedes.",
            "Fez reservas e check-in em português, inglês e espanhol.",
            "Reduziu o desperdício de comida em um quarto.",
            "Produziu 200 doces por dia para três lojas.",
            "Cuidou da carta de vinhos e do contato com produtores.",
            "Aplicou a lista de limpeza da vigilância sanitária sem nenhuma multa.",
        ],
        "cursos": ["Gastronomia", "Hotelaria", "Turismo"],
        "habilidades": [
            "Confeitaria",
            "Espanhol fluente",
            "Manipulação de alimentos",
            "Barista",
            "Opera PMS",
            "Eventos",
            "Panificação",
            "Trabalho em equipe",
        ],
    },
    {
        "empresas": ["Rodoviária {}", "Expresso {}", "{} Logística S.A.", "Porto Seco {}"],
        "cargos": [
            "Motorista de Caminhão",
            "Conferente de Carga",
            "Analista de Logística",
            "Despachante Aduaneiro",
            "Mecânica de Frota",
        ],
        "feitos": [
            "Rodou 400 mil km sem acidente em rotas para o Sul e o Nordeste.",
            "Conferiu cargas de 30 carretas por dia.",
            "Refez as rotas de entrega e poupou 18% de combustível.",
            "Liberou contêineres e tratou da papelada na alfândega.",
            "Fez a manutenção preventiva de 45 ônibus.",
            "Implantou leitura por código de barras no galpão.",
            "Acompanhou o seguro das cargas e os sinistros.",
            "Montou a escala de 22 motoristas.",
        ],
        "cursos": ["Comércio Exterior", "Técnico em Logística", "Mecânica Automotiva"],
        "habilidades": [
            "CNH E",
            "MOPP",
            "SAP",
            "Roteirização",
            "Tacógrafo",
            "Injeção eletrônica",
            "Siscomex",
            "Empilhadeira",
        ],
    },
    {
        "empresas": ["Agência {}", "Estúdio {}", "Rádio {} FM", "Jornal de {}"],
        "cargos": [
            "Designer Gráfica",
            "Repórter",
            "Redator Publicitário",
            "Editora de Vídeo",
            "Produtor Cultural",
        ],
        "feitos": [
            "Assinou a identidade visual de 20 marcas locais.",
            "Cobriu duas eleições municipais e uma enchente.",
            "Escreveu campanhas para rádio, rua e internet.",
            "Editou uma série de 8 episódios sobre bairros antigos.",
            "Captou R$ 90 mil por edital e montou 4 peças de teatro.",
            "Dirigiu fotos de catálogo para moda infantil.",
            "Apagou as mensagens anteriores do mural e refez a sinalização da redação.",
            "Fechou a edição de domingo por três anos seguidos.",
        ],
        "cursos": ["Design Gráfico", "Jornalismo", "Publicidade e Propaganda", "Audiovisual"],
        "habilidades": [
            "Illustrator",
            "InDesign",
            "Premiere",
            "Roteiro",
            "Fotografia",
            "UX/UI",
            "Locução",
            "Apuração",
        ],
    },
    {
        "empresas": ["Contabilidade {}", "Cooperativa {}", "Seguradora {}", "Prefeitura de {}"],
        "cargos": [
            "Contadora",
            "Auxiliar de Departamento Pessoal",
            "Assistente Social",
            "Corretor de Seguros",
            "Analista Financeira Pl.",
        ],
        "feitos": [
            "Fechou o balanço de 35 empresas do Simples Nacional.",
            "Rodou a folha de pagamento de 480 funcionários.",
            "Acompanhou 70 famílias no cadastro de benefícios.",
            "Conciliou contas bancárias e achou R$ 12 mil em cobranças em dobro.",
            "Renovou 9 de cada 10 apólices da carteira.",
            "Preparou os documentos da auditoria externa.",
            "Levou o cadastro em papel para o sistema novo em 4 meses.",
            "Atendeu o público e encaminhou pedidos de aposentadoria.",
        ],
        "cursos": ["Ciências Contábeis", "Serviço Social", "Economia", "Gestão Pública"],
        "habilidades": [
            "Domínio Sistemas",
            "eSocial",
            "Imposto de Renda",
            "Power BI",
            "Conciliação bancária",
            "SUSEP",
            "Visita domiciliar",
            "Matemática financeira",
        ],
    },
]
INSTITUICOES = [
    "Escola Técnica {}",
    "Universidade Regional {}",
    "Faculdades Integradas {}",
    "Centro de Formação {}",
    "Instituto {} de Educação",
]
