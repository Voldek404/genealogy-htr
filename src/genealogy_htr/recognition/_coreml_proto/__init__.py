"""Минимальный вендорный набор CoreML protobuf-схем для чтения .mlmodel.

Сгенерирован из официальных proto-файлов Apple coremltools 9.0
(mlmodel/format, лицензия BSD-3-Clause, см. LICENSE.txt). Набор ограничен
схемами Model/NeuralNetwork, необходимыми Kraken для загрузки legacy
``.mlmodel`` без установленного ``coremltools``. В ``Model.proto`` оставлены
только поля, нужные для метаданных и нейронной сети; номера полей и wire-формат
полностью совместимы с официальной схемой.
"""

from __future__ import annotations
