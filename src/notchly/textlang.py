"""
Detecta o idioma de uma frase entre os seis do Notchly (pt, en, es, fr, de, it).

Serve para a voz trocar de sotaque quando a resposta muda de idioma ("fala em
alemão"). Conta palavras muito comuns e letras características de cada idioma;
frases curtas ou ambíguas mantêm o idioma que já estava sendo falado.
"""

import re

COMMON = {
    "pt": "o a os as um uma de do da dos das em no na nos nas para pra com não nao que é e eu você voce "
          "ele ela isso esse essa este esta mas por como mais muito também tambem está esta são sao "
          "foi ser ter tem meu minha seu sua aqui agora então entao obrigado olá ola sim hoje",
    "en": "the a an and of to in is are was were it this that you your i my we with for on not do "
          "does have has be can will what how but at by from it's i'm there here yes no today",
    "es": "el la los las un una de del en y que es son con por para no sí si como pero muy más "
          "está esta estoy tu tú usted yo mi su aquí ahora también hola gracias hoy hay",
    "fr": "le la les un une des de du et est sont en dans pour avec pas ne que qui je tu vous il "
          "elle nous ce cette mais très plus oui non bonjour merci aujourd'hui c'est suis",
    "de": "der die das ein eine und ist sind nicht ich du sie wir es mit für von zu auf den dem "
          "des im ja nein bitte danke heute auch aber sehr wie was gibt hallo noch schon",
    "it": "il lo la i gli le un una di del della e è sono non che per con ma molto più io tu lei "
          "noi questo questa qui oggi anche come ciao grazie sì perché",
}
WORDS = {lang: set(words.split()) for lang, words in COMMON.items()}

# Letras e sinais que quase só aparecem num idioma
LETTERS = {
    "pt": re.compile(r"[ãõç]|ção|ções"),
    "es": re.compile(r"[ñ¿¡]|ción"),
    "fr": re.compile(r"[èêëœ]|\b(?:qu'|c'|l'|d'|j'|n')\w"),
    "de": re.compile(r"[ßäöü]|sch"),
    "it": re.compile(r"[ìò]|\b(?:gli|zz|cch)\w*|\w+zione\b"),
}
MIN_SCORE = 2        # pistas mínimas para trocar de idioma
MIN_WORDS = 3        # frases mais curtas mantêm o idioma atual


def scores(text):
    lowered = text.lower()
    words = re.findall(r"[\w']+", lowered)
    result = {}
    for lang, vocab in WORDS.items():
        score = sum(1 for word in words if word in vocab)
        pattern = LETTERS.get(lang)
        if pattern is not None:
            score += 1.5 * len(pattern.findall(lowered))
        result[lang] = score
    return result


def detect(text, current):
    """Idioma provável da frase; na dúvida, mantém `current`."""
    if len(re.findall(r"\w+", text)) < MIN_WORDS:
        return current
    ranking = scores(text)
    best = max(ranking, key=ranking.get)
    if best == current:
        return current
    if ranking[best] >= MIN_SCORE and ranking[best] >= ranking.get(current, 0) + 1.5:
        return best
    return current


# Nomes dos idiomas, escritos em qualquer um dos seis
NAMES = {
    "pt": "português portugues portuguese portugués portugais portugiesisch portoghese",
    "en": "inglês ingles english inglés anglais englisch inglese",
    "es": "espanhol spanish español espagnol spanisch spagnolo castelhano",
    "fr": "francês frances french francés français francais französisch francese",
    "de": "alemão alemao german alemán allemand deutsch tedesco",
    "it": "italiano italian italien italienisch",
}
LANGUAGE_NAME = {name: code for code, names in NAMES.items() for name in names.split()}
# Verbos de falar/responder nos seis idiomas
SPEAK = re.compile(
    r"\b(fal|respond|convers|volt|speak|talk|answer|reply|switch|habl|contest|parl|répond|repond|"
    r"sprich|sprech|red|antwort|rispond)\w*", re.I)


def requested_language(text):
    """Idioma pedido explicitamente ("fala em alemão", "speak English"), ou None."""
    lowered = (text or "").lower()
    if not SPEAK.search(lowered):
        return None
    found = [LANGUAGE_NAME[word] for word in re.findall(r"[\w']+", lowered) if word in LANGUAGE_NAME]
    return found[-1] if found else None
