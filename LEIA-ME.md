# Monitor de preços: Acer Nitro V 16 e Asus TUF Gaming F16

O programa abre as páginas dos notebooks nas lojas, lê o preço, guarda tudo num histórico
e te avisa quando o preço cai ou chega no valor que você quer pagar. Ele também gera um
relatório com gráfico (`relatorio.html`) para você analisar as movimentações.

## 1. Instalar (uma vez só)

1. Instale o **Python** em https://www.python.org/downloads/
   (no Windows, marque a caixa **"Add Python to PATH"** na instalação).
2. Coloque esta pasta onde quiser (ex.: `Documentos\monitor-precos-notebooks`).

## 2. Usar

**Windows:** clique duas vezes em `iniciar_monitor.bat`.
Ele instala o que precisa, verifica os preços, abre o relatório e continua rodando,
verificando de novo a cada 6 horas. Deixe a janela aberta (pode minimizar).

Para só abrir o relatório com o histórico: `ver_relatorio.bat`.

**Pelo terminal (qualquer sistema):**

```
pip install requests curl_cffi plyer
python monitor.py              # verifica agora e abre o relatório
python monitor.py --loop       # fica verificando a cada N horas
python monitor.py --relatorio  # só abre o relatório
```

## 3. Escolher o que monitorar: `produtos.json`

Abra o `produtos.json` no Bloco de Notas. Para cada notebook você define:

| Campo | Para que serve |
|---|---|
| `preco_alvo` | Quanto você quer pagar. Quando algum link ficar igual ou abaixo disso, você recebe o alerta 🎯. |
| `preco_min_valido` / `preco_max_valido` | Faixa de preço aceitável. Serve para ignorar valores de parcela (ex.: "10x de R$ 649") e preços de outros produtos que aparecem na página. |
| `links` | Uma linha para cada loja e versão: `loja`, `variante` (o que muda: processador, RAM, placa de vídeo) e `url`. |

Já deixei links da Kabum e da Casas Bahia que encontrei para as duas linhas.
**Confira se a configuração (processador, RAM, SSD, Windows ou Linux) é a que você quer.**
Para adicionar uma loja, copie o link da página do produto no navegador e cole em `"url"`.
Links com `"url": ""` são ignorados. Para pausar um link sem apagar, adicione `"ativo": false`.

Lojas que costumam funcionar bem: Kabum, Mercado Livre, Magazine Luiza, Casas Bahia, Amazon, Terabyte e Pichau.

### Testar um link novo
```
python monitor.py --testar "https://www.kabum.com.br/produto/..."
```
Isso mostra o preço que o programa conseguiu ler. Compare com o preço que aparece no site.
O programa usa o **menor preço válido** da página, que normalmente é o preço à vista ou no Pix.

## 4. Alertas

- No terminal e no relatório, sempre.
- **Notificação do Windows**, se o pacote `plyer` estiver instalado (o `.bat` já instala).
- **Telegram no celular (opcional):**
  1. No Telegram, fale com **@BotFather**, mande `/newbot` e copie o *token* que ele te der.
  2. Mande qualquer mensagem para o seu bot novo.
  3. Abra no navegador `https://api.telegram.org/bot<SEU_TOKEN>/getUpdates` e copie o número em `"chat":{"id": ...}`.
  4. Coloque os dois no `produtos.json`, em `"telegram": { "token": "...", "chat_id": "..." }`.

Você também recebe um alerta **📦 Voltou ao estoque** quando uma versão que estava esgotada volta a ser vendida.
Versões esgotadas aparecem em cinza no relatório, com a etiqueta "esgotado". O preço que a loja continua
mostrando nessas páginas **não** entra no histórico, porque você não consegue comprar por ele.

Você recebe um alerta quando o preço cai pelo menos `queda_minima_alerta_pct` % (1% por padrão),
quando ele chega no menor valor já visto e quando bate o preço alvo.

## 5. Quando uma loja bloquear

Algumas lojas às vezes bloqueiam programas automáticos (vai aparecer "provável bloqueio anti-robô"
ou "nenhum preço encontrado"). Nesse caso:

- Tente de novo mais tarde. Bloqueios costumam ser temporários.
- Confira se o `curl_cffi` está instalado (`pip install curl_cffi`). Ele ajuda bastante a evitar bloqueios.
- Anote o preço manualmente, e ele entra no histórico e no gráfico do mesmo jeito:
  ```
  python monitor.py --manual "Asus TUF Gaming F16 (RTX 4050 / 5050 / 5060)" Pichau 7399,90 --variante "RTX 5060"
  ```
  Use o **mesmo nome** que está no `produtos.json` para o preço aparecer junto do produto certo.

## 6. Arquivos

- `monitor.py`: o programa.
- `produtos.json`: o que monitorar e o preço alvo (você edita).
- `historico.csv`: todos os preços registrados. Abre no Excel se você quiser fazer suas próprias análises.
- `relatorio.html`: gráfico e tabela comparando lojas e versões.

## Dica para não precisar deixar o PC ligado com a janela aberta

No Windows, use o **Agendador de Tarefas**: crie uma tarefa que rode `python monitor.py --sem-abrir`
dentro desta pasta, por exemplo às 9h, 15h e 21h. Cada execução faz uma verificação e atualiza o relatório.

## Versão na nuvem (GitHub), para acompanhar pelo tablet

Esta pasta também roda sozinha no GitHub, a cada 6 horas, sem precisar do PC ligado:

- **Relatório:** https://arsenaldazueira-web.github.io/monitor-precos-notebooks/ (abra no navegador do tablet e adicione à tela inicial).
- **Alertas:** chegam no Telegram, se você configurar os segredos abaixo.
- **Histórico:** fica salvo no `historico.csv` do repositório.

Para configurar (uma vez só):
1. **Ligar o site:** no repositório, abra *Settings → Pages*. Em *Branch*, escolha `main` e a pasta `/docs` e clique em *Save*.
2. **Telegram:** em *Settings → Secrets and variables → Actions → New repository secret*, crie
   `TELEGRAM_TOKEN` (o token do @BotFather) e `TELEGRAM_CHAT_ID` (o seu número de chat, veja a seção 4).
3. **Verificar agora:** em *Actions → Verificar preços → Run workflow*.

Para mudar os produtos ou o preço alvo pelo tablet, edite o `produtos.json` pelo próprio site do GitHub
(abra o arquivo e toque no lápis ✏️). A próxima verificação já usa a versão nova.
