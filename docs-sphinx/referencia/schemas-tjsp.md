# Schemas do TJSP

Os filtros aceitos por cada método saem do schema pydantic, a fonte da
verdade da validação. A extensão `autodoc_pydantic` mostra cada campo com o
tipo, o default e os validadores, sem que a docstring do método repita a
lista.

```{eval-rst}
.. currentmodule:: juscraper.courts.tjsp.schemas

.. autopydantic_model:: InputCJPGTJSP
   :inherited-members: BaseModel

.. autopydantic_model:: InputCJSGTJSP
   :inherited-members: BaseModel
```
