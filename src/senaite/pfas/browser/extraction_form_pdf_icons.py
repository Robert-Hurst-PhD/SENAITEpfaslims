# -*- coding: utf-8 -*-
"""The lock drawings of the extraction form paper as PNG (72 px, ink #263532, clear
background). The print engine on the server (the WeasyPrint that senaite.impress
brings in, an old release) does not draw an inline svg, so the paper uses an
image, as the logo does. Made once from icons.DRAWINGS by rendering each with a
current WeasyPrint and keeping the ink as the alpha channel."""

LOCK_PNG = {
    "results": (
        "iVBORw0KGgoAAAANSUhEUgAAAEgAAABICAYAAABV7bNHAAACWklEQVR42u2bv2sUQRTHPxeu0/bCWrk2QQ5yCaII0f"
        "IsBMHO4q5Ka2GK/B1XnG0KKy9gJ9iZ0gtYRVawsElSGUx93UEs9gkiO0dys3ezs/f9wjYzzBv2s++9+bEzjY1HD5Dc"
        "WhMCARIgARIgARIgARIgSYDmUDNw/5v2PAbaQNfKj4AfwFfguz0rBSgFPgIdR333H1gAGfASOKt7iN0ChsDpDDhF6l"
        "ibodlYmhpLXM23zBMSTzsXBuyyTh7UtLySlGArMVvNOgEazAipDOhb/bo9HSvLZoTcoC4h9gT44qjrAx+A6QzPewW8"
        "d9Q/BcaxA/rlCK17NxiVUkvSRfnoTswhljrg9G84ZJ9Zm6J8lMYMqO3IOaM5bI0cOakdM6CHBWUHHvYOrtlHNIDuF5"
        "SdeNg7uWYf0STpq4KydY9JXgv4XfQedVrNXwZqq+0OARIgARKgumkRWwYtYAO466jvLaDPHnAOfAMmVZ0H9WwLIgn8"
        "0TPgdVmr/LWSPOazbUkkFYiKDvn2yrCMCGmW0D6rCJj/9cYWss9CetCgonD+quub83xyUErxJlYVdXve5O3jQS8iGq"
        "13Q4TYTkSAdkKE2FVkc77Gsj1ISw1JgARIgARIgARIgARIgCQBEiABEiABWi1AhxG952EIQMcRAToOAehdRIA+hQA0"
        "ofhobtX0Fo9bQr5JekR+b6KqugD2Q49iz+0rVU1H5P/pp6EBTYE98nsTWUW8pk/+T9770GeZ54PGwBb5hbdt3OeDFq"
        "Vz4Ccln4RdxAGqicEaUwNpJi1AAiRAAiRAAiRAq6o/NEZaLtFBMM4AAAAASUVORK5CYII="
    ),
    "method": (
        "iVBORw0KGgoAAAANSUhEUgAAAEgAAABICAYAAABV7bNHAAAC7klEQVR42u2bv4sTQRTHPzkCFrEScsTKFeSQwK3iDw"
        "R/dLniKgXBIvsfiJ6I/4F9ipx2VxtBELzaKy8HFnLHChYimKs8PLAyhXCgxY4YwkxIMrO7s5v3hYUww77d/WTemzdv"
        "disr168gMmtJEAggASSABJAAEkACSACJBNAcquZ8/VV13ACaQEu17wCfgQ/AJ3UsFKAA2AZCQ39rBBZADNwFBmV3sR"
        "rQBb5NgKNTqM7pKhuZqZLhar6uRkLD0s6RAnZcphFUVXGl4cBWQ9mqlglQZ4JLxUCk+pfVEaq2eILLdcriYreAXUNf"
        "BLwBTiaMvAfAK0P/baBfdEDfDa51foZZKVBBWhePzhbZxQIDnGjGKXugztHFo6DIgJqGmNObw1bPEJOaRQZ0TdO2ZW"
        "Fva8prFAbQRU3bvoW9/SmvUZgg/UfTtmyR5NWBH7rnKNNq/jinc6XcIYAEkAASQGVTGiWDOrACnDP0t1O4Zhs4BA6A"
        "oa95UFuVIBo5/+kx8NDVKn/J0Yh5r0oSDQ+8IiQpr3RdeEjVwfmxJ2DGtaEWsmt5jqCOp3D+qWUb82xiUIC+iAVJzX"
        "gb+AmcAq4CH4Hfjh583OYF4D7msu7peYO3DaBHwAtDDMhro6+Nvjz7GHiZtYvd1LRFOcKBpKi2OeW9pj6CXJcyXMnk"
        "+pWsR5AX5QiNBr5n0vOqBjwbmR2HPtyUT4De8f+FhTu2+UsZF6stw28BJOUOASSABJBIAAkgAbTggHYMv2WpoXRvbC"
        "0mgMY0BJ6X3cUCD56p7gug15q2px4AWpvyXlMHtKdp2yCdndNptYq+Jr03r0GbkmsN+GXoi4G3wNeMwJwh+djFVCaZ"
        "5ZVjZ0F6SFKk1/1jIbN9rJKmNrEow9oG6Z5POYtGRyOpQ26z2Dr6rRYfEs8Q82cOmQE6AZ6QfDcRezJqIjWbWe+yuE"
        "wU+8AlFbwvY34/KC0dAl9wvPWURiY9VLD6lECymhdAAkgACSABJIAE0KLqL4age0SDQEeGAAAAAElFTkSuQmCC"
    ),
    "system": (
        "iVBORw0KGgoAAAANSUhEUgAAAEgAAABICAYAAABV7bNHAAACXklEQVR42u2cP2/TQBiHH6NsYUJKlQVBJdQtGSohhq"
        "7AysBEyheogDD0c3RIaNUv0KYTAyt0zcDabhULYrFqiY2tUhlykRCci2P57Hvd30+65Qaf38fvvXfv/XGy8XgTKV93"
        "hECABEiABEiABEiABEgSoJoBPQTeAjPgOtIyA0ZAt6yRSYlcrAPsAWNjzvAO2A/tQT3gh0E4AB+AL+4DBwM0A/qGQ8"
        "pT5/1BAI1cA9Y1BgYhAOWR3wbWgCSysg5Mc975qOog3QMuPfVD4DxyjxkBx576NSCryoM2PHWnBuAs4+ZZQZtKA3rg"
        "qftkKO58LGhTpRPFn4YAfVOqEUidwM9+DrwObMMB8BW4sgSo5wJjHZPKV0DqRtSs6oeH6GLdGuEs1Xdtdi0A2m0oHe"
        "m7tqMHtNNgTN2xAKjJZLZvAVCrJEACJEAC1DZAaYP2pBYAHTYI6NACoL2GvChlxQX5pgD9coljWjOcoWvbRDafAfeB"
        "J8CbwHCOgM8YW+7AvfDcFY1iGub/1SNDdt4LDei7p+6lIUAvCtpUGtCFp27IYlMudg3wb5lfVAkow7/5dgxMWJwVik"
        "099wHPcqYFhdavVzkfNMhpzKK2Wey4Vhqkz8k/DGBJp0XhlBnFdl0DVpWuGjdXBXQFPGNxnM2apm52n4UEtNQ+cNf1"
        "5ZOIoZy4j7kOvC+TjiQRXai7/vvdlGooFxMgARIgSYAESIDaD2jC/68u+SaON5VJWwBtEeZ20Ng9W12s7V1sTph1pC"
        "k1bCklkf39ZesPqFGoE5lHz29jF1MMEiABkgRIgARIgGLUbwjBjZaClGDiAAAAAElFTkSuQmCC"
    ),
    "outside": (
        "iVBORw0KGgoAAAANSUhEUgAAAEgAAABICAYAAABV7bNHAAAD6UlEQVR42u2cMWgTURjHf5E4tUiXlBQVg4iLtIMgha"
        "ZjGweFbpam0M2hKC6dXAxxceoQHTq5iE2gixRKl7gITaGDIC2CQ8EUhIYeOIjdCnXId/Ry3iXvrneXu/b94ZHcl5fc"
        "5Zf3vvd9771L6u6D+2i564pGoAFpQBqQBqQBaUAa0CVVOoD33wAmetSrA4bleACY6VJ/G2gmGVAGqABzHt4zD1SBUW"
        "BXof5bYAk4SVoXKwJHHuEALMsP8lKx/gugkDQfVARWI7y+20kClDknHLO7vPHwng05bx7Ixd0HzbrYW8AasKPopPeA"
        "wS5O+jHwA/gEXAe2LK89AjbjCshppKoBCz4c6bE4bCdVXZ4DvAduRum4vXSxjw4tZyHki71nO85KWBFLH7QpTbwGlC"
        "L6Jb8rtuTYxEFfpBxHdH0bPsKJvrWgCvBXSkXnYp3KSeBmDeJyGlD3fj+hAWnFHlC9hy0DvAJO5TFz2QAZMgvQkjJv"
        "mzZZBMryvCyzBIFCSieglVe7RN1lh0ByFxizgbzQPigv3aouz60qOdTPBtmS4g5oQJLVKSlbYjO1Il0vNEiqgPYUbU"
        "FrpofNkO4UGiQvgGq2LH4vJq0sVEheulgRGJZSjOFoFwqkKx79wayUgZiGBIFDUgWUBvaBd1L2YxoiBA5J9UsW5ATW"
        "kxUIZvozD9wKOAdcsyXXvuMkVUBDijavOrSBV9EzKX5lQhqJexyU9wEnKGUdgk6dzSctkm64ONMo1JLzxz5ZHenhpE"
        "1dk8c/ip877uKkTThjScrmGz1+zSpnE/c1hSA1Q3sfQDc4RhK6mIpG6VzVmBNbNzi7Ls7fMxwvgNYVbWEAUrGFAscL"
        "oGNgEvgsZZLo1sZUFAocrz6oAUzHsBuGBsdPNn8opXgZ4HgBZO4NykpZJYQVBB9aDBOOF0DTiraoVQ4TzkVINUphwk"
        "kCoO0ethULpFLQcJIAqMn/c+FNy7EBvAZS8mgEfQFJWDgsAk8t8VikSgKgjIxWZpcyNKDO6zuyjVpXieEmzgNFW9Aq"
        "KNr6DmiHzsmtFt33RQelhw62oTh2sRPau1rH5fhbBM08DTxRHPr73oJMSA3as3r7tDctVUJKOdLAB5c04leUgFI+/l"
        "jg1MFWo71l19S6bUjO9EhNDjibVUwDX3GeFlWZUewroBzwU7HuGO0NDqp3CLVoz1E/p71666ThqId5r5F0E7Wb4eDs"
        "vrBlxfrmWtVvl9fno4bjN9WYItzlmroLnGo/AjE/gAzgDs7b36wy7wtbUvxcc63KkK5UEjCD/YLj10k7+SX7hoLzOO"
        "lYKaX/HifZ0x0akAakAWlAGpCWBqQBhaV/yXfePh2RasYAAAAASUVORK5CYII="
    ),
}
