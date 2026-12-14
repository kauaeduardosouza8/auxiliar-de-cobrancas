# Guia de uso

Consulte o [README](../README.md) para instalação, dados e compilação.

## Recursos

- Resultado padronizado após cada cobrança: não respondeu, número inválido, promessa, retorno, renegociação ou contestação.
- Inclusão direta de promessas pela Central do Cliente, com data, valor, observação e situação cumprida ou descumprida.
- Central de pagamentos para revisar cada correlação por listagem e classificar como pagamento parcial, total ou não realizado.
- Pesquisa e filtros por cliente, telefone, cidade, agendamento e presença em outras listagens.
- Indicadores de cobranças, contatos, promessas, renegociações e pagamentos pendentes de revisão.
- Linha do tempo do cliente com cobranças, contatos, promessas, cartas, SPC, exclusões e renegociações.
- Backup automático diário em `Backups do sistema/banco_dados/automaticos`, mantendo as 15 cópias mais recentes.

Na tela de uma listagem, a cobrança pode ser preparada no WhatsApp pelo botão de
envio ou pelo atalho `Shift+Enter`. O programa valida o telefone, abre a conversa
com uma mensagem editável e só registra a cobrança depois da confirmação manual
do operador. Não há API, automação de cliques ou confirmação automática de entrega.
Os modelos originais usam `{saudacao}`: “Bom dia” das 08h às 11h59,
“Boa tarde” das 12h às 17h59 e “Olá” nos demais horários, conforme o relógio
do computador. A saudação inicial também é atualizada ao abrir o WhatsApp
se o período mudou durante a edição. Modelos personalizados podem usar esse campo.

Na prévia de cobrança (incluindo parcelas), use **Abrir no** para escolher entre
**WhatsApp Web (nova aba)**, **WhatsApp Desktop** e **WhatsApp Web (aba aberta no Chrome)**.
A última escolha fica salva e é compartilhada entre as duas telas. A opção inicial
abre o WhatsApp Web no navegador padrão do Windows. A opção Desktop usa o aplicativo
associado a `whatsapp://send`.

Para reaproveitar uma aba do WhatsApp Web, faça a configuração uma vez no perfil do Chrome usado para as cobranças.

1. Em `chrome://extensions`, ative **Modo do desenvolvedor**, clique em **Carregar sem compactação** e selecione a pasta `extensao_whatsapp_chrome` do projeto.
2. Na prévia de cobrança do Auxiliar, selecione **WhatsApp Web (aba aberta no Chrome)** e clique em **Copiar código**.
3. No menu de extensões do Chrome, abra **Auxiliar de Cobranças — WhatsApp Web**, cole o código e clique em **Conectar**.

Com o WhatsApp Web já aberto nesse perfil, o Auxiliar abre a conversa preparada na aba usada mais recentemente. Se nenhuma aba estiver aberta, o Auxiliar pede para abrir uma. Revise a conversa, envie a mensagem no WhatsApp e confirme o envio no Auxiliar.

Mantenha o primeiro número conectado no Web do navegador padrão e o segundo no
aplicativo do Windows. Se ainda não estiverem conectados, vincule cada sessão
ao respectivo celular pelo QR Code. Para Desktop, o aplicativo deve estar instalado
e associado pelo Windows ao protocolo WHATSAPP (Aplicativos padrão).
O programa escolhe a plataforma, mas não identifica nem altera a conta remetente:
confira a conta na plataforma antes de enviar. APK em emulador Android não é o
aplicativo nativo do Windows e depende de uma integração própria do emulador.
Também é possível registrar diretamente uma cobrança feita por ligação, e-mail
ou outro meio, usando o botão de confirmação ou o atalho `Ctrl+Shift+C`. Essa rota
não abre o WhatsApp e não exige que o cliente tenha telefone cadastrado.

## Personalização visual

O botão **Aparência** no rodapé da navegação permite escolher um tema e definir a densidade compacta, padrão ou ampla das listagens. O tema muda na hora e fica salvo para as próximas sessões.

- **Padrão** mantém o visual original, com os modos claro e escuro e cor de destaque personalizável.
- **Distrito Neon** usa carvão e lima elétrica, títulos em Consolas e molduras retas.
- **Códice Real** usa pergaminho e vinho, navegação escura e títulos em Georgia.

A preferência de modo e cor de destaque do tema **Padrão** é recuperada ao voltar a ele.
Em **Aparência → Reordenar abas**, selecione uma aba, use **Subir** ou **Descer** e clique em **Salvar**. Para voltar à sequência original, use **Restaurar padrão** e salve.
Em **Aparência → DDD padrão**, é possível informar opcionalmente um código de área de dois dígitos para completar telefones locais de oito ou nove dígitos cadastrados ou importados sem DDD.
As cores dos textos são adaptadas ao tema para manter o contraste em painéis, campos, seleções e botões.

Os ícones da navegação usam desenhos vetoriais simples, tamanho e cor padronizados. Quando o menu está recolhido, os ícones permanecem centralizados e exibem tooltips. Os botões da interface possuem transição suave de hover.

O código-fonte e o executável utilizam o mesmo banco definitivo por meio de `app_paths.py`.

Aplicação desktop local para organizar listagens de cobrança de crediário, importar os relatórios Excel do ERP e sugerir possíveis pagamentos para revisão manual. Os arquivos de pagamentos não inferem valores; valores são registrados somente nas negociações e parcelas informadas pelo operador. O sistema nunca exclui clientes automaticamente.

## Navegação pelo teclado

- `Ctrl + ↑/↓`: percorre as áreas na ordem exibida na barra lateral.
- `Ctrl + B`: recolhe ou restaura a barra de navegação lateral.
- `Alt + 1` a `Alt + 8`: abre a área na posição correspondente da barra lateral.
- `Ctrl + Page Up/Page Down`: troca a aba interna ativa.
- Setas `↑/↓`: percorrem as linhas da listagem aberta.
- `Alt + ←/→`: troca os filtros dentro de uma listagem.
- `Ctrl + F`: posiciona o foco na busca ou na tabela principal.
- `F6` e `Shift + F6`: percorrem os controles da tela.
- `Enter`: atualiza a situação na listagem ou abre o registro selecionado nas demais telas.
- `Shift + Enter`: abre a prévia de cobrança para a linha selecionada; o registro depende da confirmação do operador.
- `Insert` e `Delete`: incluem ou excluem parcelas e registros quando a tela permitir.
- `Esc`: volta da listagem ou fecha o diálogo atual.
- `F1`: apresenta a relação completa dos atalhos.

Ao abrir uma área ou trocar uma aba interna, a tabela visível recebe o foco automaticamente. Assim, as setas podem ser usadas imediatamente para percorrer as linhas, sem clicar previamente na tabela.

## Fluxo sugerido

1. Em **Listagens**, crie uma listagem com nome e data de referência.
2. Abra a listagem e importe o relatório de inadimplentes (`.xlsx`) ou adicione clientes já cadastrados.
3. Em **Pagamentos**, use **Importar** para uma planilha diária com nome no formato `ddmmaaaa.xlsx`. Para um relatório consolidado, use **Importar por período**, informe a data inicial e a final e escolha o arquivo `.xlsx`.
4. Confira a data ou o período na prévia e confirme a importação. O cruzamento usa as listagens em aberto e, no caso do relatório consolidado, associa cada detecção ao lote e ao intervalo informado. O período aparece na conferência e no **Histórico de importações**.
5. Confira cada ocorrência por listagem e classifique como pagamento parcial, total ou não realizado. Pagamentos totais são movidos para a aba **Pagos** da respectiva listagem.

## Fluxos de trabalho

- Cálculo automático dos dias de atraso a partir da data de referência da listagem.
- Painel **Acompanhamento** com totais de contatos para hoje, retornos atrasados, clientes sem telefone e cartas prontas para encaminhamento.
- Etapas operacionais: Cobrança, Carta enviada, SPC/Advocacia e Negociação.
- Agendamento do próximo contato com uma anotação de retorno.
- Registro da data da carta e cálculo do prazo de encaminhamento ao SPC (25 dias por padrão, ajustável).
- Registro da data de inclusão no SPC/advocacia.
- Controle de negociação com valor total, valor e quantidade de parcelas, parcelas abertas e pagamentos anotados.
- Grade operacional da listagem com atraso, etapa, agendamento e última mensagem.
- Áreas exclusivas de navegação para **Cartas enviadas**, clientes em **Negociação** e em **SPC/Advocacia**.
- Em **Cartas enviadas → Sugestões de envio**, cada cliente aparece uma vez ao completar quatro meses desde a data de referência da listagem em aberto mais antiga. Clientes em **Cartas enviadas** ou **SPC / Advocacia** ficam fora da fila. Use **Registrar envio** para informar a data da carta e o prazo para SPC.
- Em **SPC / Advocacia → Sugestões de encaminhamento**, aparecem clientes de **Cartas enviadas** cuja listagem segue em aberto e cujo prazo para SPC já foi atingido. Use **Registrar inclusão** para informar a data e mover o registro para **Encaminhamentos registrados**.
- Em ambas as filas, **Excluir sugestão** grava o descarte para aquela listagem e preserva o cadastro, o vínculo e o histórico. Uma sugestão pode surgir quando outra listagem do cliente passar a cumprir os critérios.
- Em **Cartas enviadas**, selecione um registro e use **Retirar de Cartas** ou **Delete**. Após a confirmação, somente aquele vínculo volta para Cobrança, preservando cadastro, histórico, data da carta e situação nas listagens. O motivo é opcional e a retirada fica registrada no histórico. **Excluir da listagem** continua sendo uma ação independente; ela não retira o cliente de Cartas enviadas. Para retornar ao acompanhamento da carta, registre-a novamente pela Central.
- A área **Listagens** separa automaticamente os registros em abas anuais, criando uma nova aba quando houver listagens de outro ano.
- Identificadores coloridos na listagem: envelope dourado para carta enviada, círculo verde para negociação e losango vermelho para SPC/Advocacia.
- Na coluna **Indicadores**, o ícone de dois quadrados sobrepostos sinaliza uma cobrança registrada nos últimos sete dias em outra listagem ativa. Passe o mouse para ver a listagem de origem e a data e hora do registro mais recente.
- Flags por data para clientes em outras listagens abertas: verde no mês seguinte sem histórico anterior, amarela no mês anterior, laranja em dois meses/listagens anteriores e vermelha a partir de três meses/listagens anteriores. Registros pagos ou excluídos não entram no cálculo.
- Duplo clique no nome do cliente para abrir diretamente seu acompanhamento.
- Expansão e recolhimento suaves do menu lateral.
- No painel de acompanhamento, **Enviar carta** abre uma tela para informar a data e o prazo até o SPC; **Encaminhar ao SPC** abre uma tela própria para registrar a data de inclusão.
- A listagem principal não exibe uma coluna de etapa; a separação é feita pelas áreas dedicadas e pelos identificadores visuais.
- A janela do cliente funciona como uma **central de ações**, reunindo um resumo de contatos, carta, SPC, negociação e pagamento, além dos botões para executar cada processo.
- Não há seleção manual de etapa: o cliente é direcionado à aba correta ao registrar uma carta, um encaminhamento ao SPC ou uma renegociação.
- O **agendamento de pagamento** é feito diretamente na listagem, pelo botão correspondente ou com duplo clique na coluna. A janela permite informar data e observação, alterar o combinado ou remover o agendamento.
- Datas de pagamento agendadas aparecem em verde; agendamentos vencidos ficam vermelhos para facilitar a priorização.
- A renegociação solicita valor total, quantidade de parcelas e primeiro vencimento; o sistema calcula os valores e gera automaticamente todos os vencimentos mensais.
- Cada parcela pode ser marcada como paga ou reaberta individualmente na tabela do cliente.
- Ao confirmar o pagamento da última parcela em aberto, o acordo é arquivado automaticamente e sai das negociações ativas. Parcelas, datas de pagamento, cadastro e situação nas listagens são preservados, com o motivo registrado no histórico. A regra depende da marcação das parcelas como pagas; importações ou exclusões de parcelas não confirmam quitação.
- Consulte acordos quitados em **Negociações → Arquivadas / histórico**. Para corrigir um pagamento, use **Restaurar negociação** antes de reabrir a parcela; a proteção contra outro acordo ativo continua valendo.
- Na Central → **Parcelas**, selecione uma parcela aberta e use **Enviar cobrança**, ao lado de **Ajustar negociação**. A prévia usa número, valor, vencimento e data do acordo da parcela selecionada; não substitui essa parcela pela mais antiga nem inclui outros meses pendentes.
- Na Central → **Parcelas**, selecione uma parcela aberta e use **Agendar pagamento**. A data e a observação ficam vinculadas àquela parcela, sem alterar seu vencimento. O botão passa a **Alterar agendamento** e permite cancelar o combinado, mantendo o histórico. Ao marcar a parcela como paga, seu agendamento é encerrado; reabrir o pagamento não restaura automaticamente o compromisso anterior.
- O acompanhamento das listagens mostra a data mais próxima entre promessas gerais e parcelas agendadas do vínculo. Negociações arquivadas não alimentam esse acompanhamento. Antes de excluir uma parcela agendada (inclusive ao reduzir a quantidade do acordo), cancele seu agendamento.
- Integrações externas de leitura que consultem a tabela de parcelas podem utilizar a data agendada como referência de lembrete sem duplicar o registro, preservando o vencimento original; marcações externas de envio não confirmam pagamento no Auxiliar.
- Apenas na aba **Negociações**, parcelas vencidas deixam de colorir o fundo e a borda das linhas. Os indicadores de atraso e as cores das demais abas permanecem disponíveis.
- A coluna **Parcela em aberto**, exclusiva de Negociações, mostra a menor data esperada de pagamento entre as parcelas ainda abertas: prioriza a mais antiga em atraso ou, se não houver atraso, a próxima a vencer. Para cada parcela, usa a data agendada quando informada; caso contrário, seu vencimento. O cabeçalho permite ordenar cronologicamente. O detalhe ao passar o mouse identifica a parcela e seu vencimento original; sem parcelas abertas, mostra **—**.
- O modelo **Lembrete da parcela selecionada** pode ser editado em **Mensagens → Modelos**. A regra **Parcela selecionada na Central** define o modelo desse botão. Campos específicos: `{numero_parcela}`, `{valor_parcela}`, `{quantidade_parcelas}`, `{data_negociacao}` e `{vencimento}`.
- Confira ou edite o texto, escolha o telefone e abra o WhatsApp. Envie manualmente e confirme depois: somente a confirmação cria o histórico, guardando a identificação da parcela e o texto preparado. Cancelar ou apenas abrir a conversa não registra cobrança. Parcelas pagas ou de acordos arquivados não podem ser cobradas por esse botão.
- Ao importar uma nova listagem de pagamentos, clientes com vínculos em aberto, inclusive negociações, são identificados na Central de Pagamentos para revisão manual. Nenhuma parcela é baixada automaticamente.

Para testar sem misturar dados, configure `AUXILIAR_COBRANCAS_DADOS` e
`AUXILIAR_COBRANCAS_BACKUPS` para pastas de teste antes de executar `main.pyw`.
Sem essas variáveis, o código-fonte e o executável utilizam o mesmo banco oficial.

Na tela de uma listagem, selecione o cliente e use o botão de envio ou `Shift+Enter`.
O botão de configuração ao lado do WhatsApp abre a aba **Mensagens** (`Alt+8` na ordem padrão).
Em **Modelos**, crie e nomeie estilos, ajuste os textos e insira campos automáticos
no cursor. A prévia usa dados fictícios e permite simular cada situação, sem enviar
ou registrar cobranças. Salve pelo botão ou por `Ctrl+S`. Textos já salvos são preservados;
trocar de modelo com alterações pendentes pede confirmação antes de descartá-las.
Para remover um modelo salvo, selecione-o e clique em **Excluir modelo**. A confirmação
avisa sobre alterações não salvas; cancelar mantém o texto em edição. As regras que
usavam o modelo excluído passam para o modelo de cobrança comum (ou outro disponível,
se ele também for excluído). A última escolha de envio é limpa apenas se apontava
para o modelo removido. Modelos excluídos não reaparecem ao reiniciar, e o histórico
de cobranças é preservado. É necessário manter pelo menos um modelo disponível.

Em **Por situação**, escolha um modelo para cada caso e pressione **Salvar regras**.
A escolha automática, usada quando ainda não há um último modelo de envio salvo e válido,
segue esta prioridade: várias listagens em aberto; SPC / Advocacia;
negociação com parcela em atraso; negociação; carta enviada; pagamento agendado em atraso;
pagamento agendado; cobrança comum. Atraso significa data anterior a hoje, não vencimento
no próprio dia. Depois da prioridade de várias listagens, valem a etapa e as datas do
vínculo selecionado. Clientes sem telefone válido ou com vínculo encerrado continuam
bloqueados para envio. O modelo da cobrança comum mantém o padrão anterior.

Quando o cliente tem mais de uma listagem em aberto, a regra inicial usa
**Cobrança de todos os meses em aberto**, preservando os textos personalizados existentes.
Esse modelo informa os meses/anos pendentes e todas as listagens com suas datas,
da mais antiga à mais recente, independentemente da listagem selecionada. Ao escolher
outro estilo para essa situação, inclua `{listagens_abertas}` e `{meses_pendentes}`
para manter o detalhamento. A troca manual por outro modelo
é imediata: basta selecioná-lo para substituir o texto da prévia, sem botão adicional.
A próxima abertura usa o último modelo selecionado, mesmo após fechar o programa ou
trocar de cliente. Os campos são preenchidos novamente com os dados atuais; o rascunho
editado de uma cobrança não é reutilizado para outro cliente. A escolha é guardada
mesmo ao cancelar a prévia, sem enviar mensagem nem registrar cobrança.

Campos disponíveis: `{nome}`, `{nome_completo}`, `{codigo}`, `{cidade}`, `{listagem}`,
`{referencia}`, `{vencimento}`, `{quantidade_anteriores}`, `{listagens_anteriores}`,
`{listagens_abertas}`, `{meses_pendentes}`, `{datas_em_aberto}`, `{quantidade_listagens}`,
`{agendamento}`, `{data_carta}` e `{situacao}`.
`{agendamento}` é a data combinada para pagamento; `{data_carta}` é a data de envio
registrada no vínculo; `{situacao}` é o nome da situação detectada.
`{listagens_abertas}` inclui todas as listagens pendentes. `{meses_pendentes}` informa
os meses/anos sem repetições e `{datas_em_aberto}` reúne as datas sem repetições.
Listagens distintas no mesmo mês continuam separadas no detalhamento. Vencimento é a data
da próxima parcela aberta de negociação ativa; sem parcela, aparece **não informado**.
A referência da listagem não é tratada como vencimento. Campos desconhecidos são
recusados ao salvar. Use `{{` e `}}` para escrever chaves literais.

O modelo **Cobrança de todos os meses em aberto** inclui listagens anteriores, posteriores e da mesma data,
desde que estejam em aberto; vínculos excluídos/pagos não entram. O campo
`{listagens_anteriores}` continua restrito a referências menores que a selecionada.
O escopo segue a operação existente: inclui SPC e
negociações; arquivadas só entram quando têm negociação ativa com parcelas abertas.
Não há soma de valores nem baixa ou marcação automática nas outras listagens.
A tabela mantém as flags de acompanhamento e acrescenta um telefone roxo para
**Somente telefone fixo cadastrado**, sem substituir os demais indicadores.
A identificação considera os três telefones: deve existir ao menos um número,
e todos precisam ter formato brasileiro de fixo (DDD + oito dígitos, começando
com 2, 3, 4 ou 5 após o DDD), conforme a
[Anatel](https://www.gov.br/anatel/pt-br/regulado/numeracao/perguntas-frequentes).
Celular, rádio ou número incompleto entre os contatos impede essa flag.
Ela é calculada também para os cadastros existentes e atualizada ao editar ou
importar telefones, sem gravar uma classificação no banco. O filtro **Somente fixo**
nas listagens permite reunir esses clientes. A indicação também aparece no cadastro,
na Central do Cliente e nas tabelas operacionais e de pagamentos.
O formato não informa se a linha é residencial ou comercial, se está ativa ou se
possui WhatsApp; a flag não bloqueia o envio nem marca o cliente como **Sem número**.

Confira a prévia editável e o telefone escolhido e pressione **Abrir WhatsApp**.
Envie manualmente no WhatsApp e, ao retornar, confirme o envio. Não há API oficial
nem envio automático. Abrir, cancelar ou falhar ao abrir não cria cobrança.
Cada confirmação guarda data/hora, vínculo original, telefone, modelo e o texto
preparado no sistema. Alterações feitas diretamente no WhatsApp não são capturadas.
Na Central do Cliente, aba **Cobranças**, selecione o registro e use **Ver mensagem**.
Registros antigos permanecem intactos, sem inventar texto ou canal de envio.
Modelos aceitam até 1.200 caracteres antes do preenchimento; a mensagem preenchida
aceita até 20.000. Nada é truncado: acima do limite, revise a prévia antes de abrir.
Para registrar uma cobrança feita por ligação, e-mail ou outro canal, use o botão
**Registrar cobrança por outro meio** ou `Ctrl+Shift+C` e confirme a operação.
Nenhuma janela do WhatsApp será aberta nesse fluxo.

O importador lê `Código`, `Nome Cliente`, `CPF`, `Cidade` e até três colunas de
telefone. Quando existir uma coluna `Celular` ou `Celular do Cliente`, ela tem
prioridade; `Telefone 1`, `Telefone 2`, `Telefone 3`, `Fone` e `WhatsApp` também
são reconhecidos. Linhas sem código são ignoradas com aviso; arquivos sem as
colunas obrigatórias apresentam uma mensagem amigável.
Os telefones são armazenados somente com dígitos, sem repetições. Quando um DDD
padrão está configurado (em **Aparência** ou pela variável de ambiente
`AUXILIAR_COBRANCAS_DDD_PADRAO`), números de oito ou nove dígitos recebem
automaticamente esse DDD; o código internacional `55`, quando informado, é
removido do cadastro nacional e reaplicado somente ao montar o endereço do
WhatsApp.
