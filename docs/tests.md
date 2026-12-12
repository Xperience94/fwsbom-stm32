# Suite de tests

fwsbom-stm32 est testé à deux niveaux :

| Niveau | Où | Ce qu'il vérifie | Durée |
|---|---|---|---|
| Tests unitaires (54) | `tests/test_*.py` | Chaque règle de détection, sur de petites arborescences et des `.map` écrits à la main | < 1 s |
| Tests d'intégration (40 exemples de ST + 9 projets d'utilisateurs, × 10 tests) | `tests/integration/test_stm32_builds.py` | Le SBOM de **vrais firmwares STM32 compilés**, comparé à ce qui est réellement dans le binaire | 1 à 3 min par exemple, en parallèle |

Les tests unitaires ne peuvent pas voir qu'un composant est oublié dans un vrai projet : leurs arborescences
sont inventées. Les tests d'intégration, si : sur les exemples de ST, et sur de vrais projets d'utilisateurs
publiés sur GitHub.

## Tests d'intégration

### Le principe

Pour chaque exemple officiel de ST, la suite :

1. **récupère le package STM32Cube** de la famille, figé sur une version, en ne téléchargeant que ce qui
   sert à l'exemple (`tools/ci/fetch_cube.py`) ;
2. **compile le projet** avec arm-none-eabi-gcc, comme l'IDE (`tools/ci/build_cubeide.py`, voir plus bas) ;
3. **génère le SBOM** avec fwsbom, en ligne de commande, comme un utilisateur ;
4. **le compare à deux sources indépendantes de fwsbom** :
   - les **infos DWARF** du `.elf` (`arm-none-eabi-nm -l`) : de quel fichier source vient chaque octet
     placé dans le binaire ;
   - les **fichiers `.d`** du compilateur : chaque en-tête et chaque fichier réellement lu.

Si fwsbom oublie un composant, en invente un, ou se trompe de version, un test échoue.

### Familles couvertes

**28 familles STM32 testées sur de vrais builds** : toutes celles qui ont un package STM32Cube public. 8
cœurs différents, de Cortex-M0 à Cortex-M55, plus le Cortex-A7 du STM32MP13.

| Catégorie ST | Familles testées | Cœurs |
|---|---|---|
| Usage général | C0, F0, F1, F3, G0, G4, **G5** | Cortex-M0, M0+, M3, M4F, M33 |
| Ultra-basse consommation | L0, L1, L4, L5, U0, U3, U5 | Cortex-M0+, M3, M4F, M33 |
| Haute performance | F2, F4, F7, H5, H7, H7RS, N6 | Cortex-M3, M4F, M7, M33, M55 |
| Sans fil | WB, WB0, WBA, WL | Cortex-M0+, M4, M4F, M33 |
| Microprocesseurs (firmware hors Linux) | MP1 (coprocesseur M4), MP2 (coprocesseur M33), MP13 (Cortex-A7 bare metal) | Cortex-M4, M33, A7 |

**STM32G5** appartient à la nouvelle génération « STM32Cube 2 » : projets CMake au lieu de STM32CubeIDE,
arborescence `arch/`, `stm32g5xx_drivers/` (HAL2), `stm32g5xx_dfp/`, `middleware/`, `part_drivers/`,
`utilities/`, et chaque composant est un pack CMSIS (`STMicroelectronics.<nom>.pdsc`). fwsbom et la suite
gèrent les deux générations.

Pas testables :

| Famille | Pourquoi |
|---|---|
| STM32V8 | Aucun package STM32Cube public : pas de pilotes, pas d'en-têtes, pas de script de liens à compiler ou à analyser. On ne peut pas fabriquer un projet sans les fichiers du fabricant. |
| STM32MP1 / MP2, partie Linux | La partie Cortex-A tourne sous Linux (OpenSTLinux) : son SBOM se fait avec les outils Yocto, pas avec fwsbom. Les firmwares des coprocesseurs Cortex-M, eux, sont testés. |

Pour les familles à deux images (H7RS : boot + application ; MP2 : sécurisé + non sécurisé ; N6 : FSBL),
la suite compile une seule image, celle de l'exemple, comme le ferait l'IDE projet par projet.

### Les exemples

La liste est dans [`tests/integration/examples.json`](../tests/integration/examples.json), avec le dépôt
GitHub et la version de chaque package. « Code fournisseur placé » : octets de code ST et tiers présents
dans le binaire ; dans les 40 exemples (2,82 Mo au total), **100 %** de ces octets sont couverts par le
SBOM.

| Exemple | Package | Cœur | Code fournisseur placé | Composants principaux (hors HAL, CMSIS, newlib) |
|---|---|---|---|---|
| `C0_Tx_Thread_MsgQueue` | STM32CubeC0 1.4.1 | Cortex-M0+ | 7,2 ko, 71 fichiers | Eclipse ThreadX 6.4.0 |
| `F0_FatFs_uSD` | STM32CubeF0 1.12.0 | Cortex-M0 | 14,7 ko, 44 fichiers | BSP STM32072B_EVAL 2.1.9, FatFs R0.11 |
| `F1_LwIP_TCP_Echo_Server` | STM32CubeF1 1.8.7 | Cortex-M3 | 90,1 ko, 140 fichiers | BSP Common 4.0.1, BSP STM3210C_EVAL 6.1.1, BSP ili9320 1.2.2, BSP ili9325 1.2.3, BSP stmpe811 2.0.0, Utilities Fonts 1.0.3, Utilities Log 1.0.4, lwIP 2.0.3 |
| `F2_LwIP_HTTP_Server_Netconn_RTOS` | STM32CubeF2 1.9.6 | Cortex-M3 | 97,4 ko, 183 fichiers | BSP STM32F2xx_Nucleo_144 1.0.3, FreeRTOS-Kernel 10.3.1, lwIP 2.0.3 |
| `F3_FatFs_uSD` | STM32CubeF3 1.12.0 | Cortex-M4F | 13,6 ko, 45 fichiers | BSP STM32303C_EVAL 2.1.5, FatFs R0.11 |
| `F4_FatFs_USBDisk` | STM32CubeF4 1.29.0 | Cortex-M4F | 23,5 ko, 67 fichiers | BSP Common 4.0.1, BSP STM324x9I_EVAL 3.0.4, BSP stmpe1600 1.1.2, FatFs R0.12c, STM32 USB Host Library 3.5.5 |
| `F4_FatFs_USBDisk_MultipleAccess_RTOS` | STM32CubeF4 1.29.0 | Cortex-M4F | 45,8 ko, 93 fichiers | BSP Common 4.0.1, BSP STM324x9I_EVAL 3.0.4, BSP stmpe1600 1.1.2, FatFs R0.12c, FreeRTOS-Kernel 10.3.1, STM32 USB Host Library 3.5.5 |
| `F4_HID_Standalone` | STM32CubeF4 1.29.0 | Cortex-M4F | 15,9 ko, 53 fichiers | BSP Common 4.0.1, BSP STM324x9I_EVAL 3.0.4, BSP stmpe1600 1.1.2, STM32 USB Device Library 2.11.6 |
| `F4_LibJPEG_Decoding` | STM32CubeF4 1.29.0 | Cortex-M4F | 63,9 ko, 112 fichiers | BSP Common 4.0.1, BSP STM324x9I_EVAL 3.0.4, BSP ampire480272 1.0.4, BSP ampire640480 1.0.4, BSP stmpe1600 1.1.2, BSP stmpe811 2.0.3, FatFs R0.12c, LibJPEG 8d, Utilities Fonts 1.0.3 |
| `F4_LwIP_HTTP_Server_Socket_RTOS` | STM32CubeF4 1.29.0 | Cortex-M4F | 142,9 ko, 201 fichiers | BSP Common 4.0.1, BSP STM324x9I_EVAL 3.0.4, BSP ampire480272 1.0.4, BSP ampire640480 1.0.4, BSP dp83848 1.0.2, BSP stmpe811 2.0.3, FreeRTOS-Kernel 10.3.1, Utilities Fonts 1.0.3, Utilities Log 1.0.4, lwIP 2.1.2 |
| `F4_SSL_Server` | STM32CubeF4 1.29.0 | Cortex-M4F | 215,2 ko, 277 fichiers | BSP Common 4.0.1, BSP STM324x9I_EVAL 3.0.4, BSP ampire480272 1.0.4, BSP ampire640480 1.0.4, BSP stmpe811 2.0.3, FreeRTOS-Kernel 10.3.1, Mbed TLS 2.16.2, Utilities Fonts 1.0.3, Utilities Log 1.0.4, lwIP 2.1.2 |
| `F4_USBH_DynamicSwitch` | STM32CubeF4 1.29.0 | Cortex-M4F | 70,4 ko, 109 fichiers | BSP Common 4.0.1, BSP STM324x9I_EVAL 3.0.4, BSP ampire480272 1.0.4, BSP ampire640480 1.0.4, BSP stmpe1600 1.1.2, BSP stmpe811 2.0.3, FatFs R0.12c, STM32 USB Host Library 3.5.5, Utilities Fonts 1.0.3, Utilities Log 1.0.4 |
| `F7_LwIP_HTTP_Server_Socket_RTOS` | STM32CubeF7 1.18.0 | Cortex-M7 (FPU double) | 132,7 ko, 205 fichiers | BSP Common 4.0.1, BSP STM32F769I_EVAL 2.1.2, BSP dp83848 1.0.2, BSP otm8009a 1.0.7, FreeRTOS-Kernel 10.2.1, Utilities Fonts 1.0.0, Utilities Log 1.0.1, lwIP 2.1.2 |
| `G0_FatFs_MultiAccess_RTOS` | STM32CubeG0 1.6.3 | Cortex-M0+ (sans FPU) | 37,2 ko, 73 fichiers | BSP STM32G0C1E-EV 1.0.2, FatFs R0.12c, FreeRTOS-Kernel 10.3.1 |
| `G4_USBPD_Consumer` | STM32CubeG4 1.6.3 | Cortex-M4F | 25,6 ko, 95 fichiers | FreeRTOS-Kernel 10.3.1, STM32 USB-PD Core Library 4.3.1, STM32 USB-PD Device Library 5.3.1, Utilities TRACER_EMB 1.12.0 |
| `G5_FileX_NOR_MultiAccess_FreeRTOS` | STM32CubeG5 2.0.0 | Cortex-M33 (STM32Cube 2, projets CMake) | 78,0 ko, 163 fichiers | Eclipse ThreadX FileX 6.5.1, Eclipse ThreadX LevelX 6.5.1, FreeRTOS-Kernel 11.3.1, Part driver w25q128j 2.1.1, Utilities syscalls 2.0.2 |
| `G5_STCryptoLib_ML_DSA` | STM32CubeG5 2.0.0 | Cortex-M33 (STM32Cube 2, projets CMake) | 4,2 ko, 111 fichiers | STM32 stcryptolib 2.3.0, Utilities syscalls 2.0.2 |
| `G5_USBPD_DRP_FreeRTOS` | STM32CubeG5 2.0.0 | Cortex-M33 (STM32Cube 2, projets CMake) | 53,1 ko, 113 fichiers | FreeRTOS-Kernel 11.3.1, Part driver tcpp0203 2.0.0, STM32 usbpd 2.0.0, Utilities syscalls 2.0.2 |
| `G5_USBX_Host_HUB_MSC_HID_FreeRTOS` | STM32CubeG5 2.0.0 | Cortex-M33 (STM32Cube 2, projets CMake) | 131,5 ko, 354 fichiers | Eclipse ThreadX FileX 6.5.1, Eclipse ThreadX USBX 6.5.1, FreeRTOS-Kernel 11.3.1, Utilities advanced_trace 2.1.2, Utilities syscalls 2.0.2 |
| `H5_Nx_SNTP_Client` | STM32CubeH5 1.7.0 | Cortex-M33 | 68,4 ko, 291 fichiers | BSP lan8742 1.0.4, Eclipse ThreadX 6.4.0, Eclipse ThreadX NetX Duo 6.4.0 |
| `H7RS_LwIP_HTTP_Server_Netconn_RTOS` | STM32CubeH7RS 1.3.0 | Cortex-M7 | 123,6 ko, 193 fichiers | BSP lan8742 1.0.3, FreeRTOS-Kernel 10.6.2, lwIP 2.2.1 |
| `H7_LibJPEG_Decoding` | STM32CubeH7 1.13.1 | Cortex-M7 (FPU double) | 71,8 ko, 148 fichiers | BSP Common 7.0.0, BSP STM32H743I-EVAL 3.3.3, BSP ampire640480 1.0.3, BSP exc7200 2.0.1, BSP is42s32800g 1.0.1, BSP mfxstm32l152 3.0.2, BSP ts3510 2.0.0, FatFs R0.12c, LibJPEG 8d, Utilities Fonts 2.0.4, Utilities lcd 2.0.3 |
| `H7_SSL_Server` | STM32CubeH7 1.13.1 | Cortex-M7 (FPU double) | 305,4 ko, 343 fichiers | BSP Common 7.0.0, BSP STM32H743I-EVAL 3.3.3, BSP ampire640480 1.0.3, BSP is42s32800g 1.0.1, BSP lan8742 1.0.4, BSP mfxstm32l152 3.0.2, FreeRTOS-Kernel 10.6.2, Mbed TLS 2.16.2, Utilities Fonts 2.0.4, Utilities Lcd_Trace 2.0.2, Utilities lcd 2.0.3, lwIP 2.2.1 |
| `L0_FreeRTOS_Queues` | STM32CubeL0 1.12.4 | Cortex-M0+ | 10,4 ko, 49 fichiers | BSP STM32L0538-Discovery 1.3.0, FreeRTOS-Kernel 10.2.1 |
| `L1_USBD_DFU_Standalone` | STM32CubeL1 1.10.6 | Cortex-M3 | 12,1 ko, 49 fichiers | BSP STM32L1xx_Nucleo 1.1.4, STM32 USB Device Library 2.5.2 |
| `L4_FatFs_uSD_DMA_RTOS` | STM32CubeL4 1.18.2 | Cortex-M4F | 38,2 ko, 82 fichiers | BSP Common 5.1.2, BSP STM32L476G_EVAL 2.1.8, BSP stmpe1600 1.1.1, BSP stmpe811 2.0.3, FatFs R0.12c, FreeRTOS-Kernel 10.3.1 |
| `L4_USBD_MSC_Standalone` | STM32CubeL4 1.18.2 | Cortex-M4F | 26,4 ko, 76 fichiers | BSP Common 5.1.2, BSP STM32L476G_EVAL 2.1.8, BSP stmpe1600 1.1.1, BSP stmpe811 2.0.3, STM32 USB Device Library 2.11.5 |
| `L5_USBD_CDC_Standalone` | STM32CubeL5 1.6.0 | Cortex-M33 | 21,5 ko, 60 fichiers | BSP STM32L5xx_Nucleo 1.0.4, STM32 USB Device Library 2.11.5 |
| `MP13_FreeRTOS_Semaphore` | STM32CubeMP13 1.2.0 | Cortex-A7 (bare metal) | 289,3 ko, 71 fichiers | BSP Common 7.2.1, BSP STM32MP13xx_DISCO 1.2.0, BSP mcp23x17 1.0.1, FreeRTOS-Kernel 10.6.2 |
| `MP1_OpenAMP_FreeRTOS_echo` | STM32CubeMP1 1.7.0 | Cortex-M4 (coprocesseur du Cortex-A7) | 59,0 ko, 121 fichiers | BSP STM32MP15xx_DISCO 1.7.0, FreeRTOS-Kernel 10.6.2, OpenAMP 1.1.0, STM32 OpenAMP integration, libmetal 1.1.0 |
| `MP2_FreeRTOS_ThreadCreation` | STM32CubeMP2 1.4.0 | Cortex-M33 (coprocesseur du Cortex-A35) | 68,5 ko, 100 fichiers | BSP STM32MP215F-DK 1.4.0, BSP stpmic2l 1.0.0, FreeRTOS-Kernel 10.6.2, Utilities CoproSync, Utilities ResourcesManager |
| `N6_Nx_PTP_Client` | STM32CubeN6 1.4.1 | Cortex-M55 | 74,1 ko, 305 fichiers | BSP lan8742 1.0.4, Eclipse ThreadX 6.4.0, Eclipse ThreadX NetX Duo 6.4.0 |
| `U0_Fx_SRAM_File_Edit` | STM32CubeU0 1.3.0 | Cortex-M0+ | 24,4 ko, 81 fichiers | Eclipse ThreadX FileX 6.4.0 |
| `U3_Ux_Device_CDC_ACM` | STM32CubeU3 1.5.0 | Cortex-M33 | 33,5 ko, 184 fichiers | Eclipse ThreadX 6.4.0, Eclipse ThreadX USBX 6.4.0 |
| `U5_Nx_MQTT_Client` | STM32CubeU5 1.9.0 | Cortex-M33 | 140,2 ko, 508 fichiers | BSP mx_wifi 2.3.5, Eclipse ThreadX 6.4.0, Eclipse ThreadX NetX Duo 6.4.0 |
| `U5_Ux_Device_HID_CDC_ACM` | STM32CubeU5 1.9.0 | Cortex-M33 | 60,1 ko, 271 fichiers | BSP B-U585I-IOT02A 1.4.2, BSP tcpp0203 1.2.2, Eclipse ThreadX 6.4.0, Eclipse ThreadX USBX 6.4.0, STM32 USB-PD Core Library 4.3.3, STM32 USB-PD Device Library 3.3.2 |
| `WB0_BLE_Beacon` | STM32CubeWB0 1.5.0 | Cortex-M0+ | 8,8 ko, 90 fichiers | BSP STM32WB0x-nucleo 1.2.0, STM32 BLE 1.5.0, Utilities sequencer 1.7.0, Utilities tiny_lpm 1.4.2 |
| `WBA_BLE_HeartRate` | STM32CubeWBA 1.11.0 | Cortex-M33 | 11,8 ko, 126 fichiers | BSP STM32WBAxx_Nucleo 1.2.1, STM32 WPAN 2.11.0, Utilities sequencer 1.12.1, Utilities tim_serv 1.4.0, Utilities tiny_lpm 1.5.2 |
| `WB_BLE_HeartRate` | STM32CubeWB 1.25.0 | Cortex-M4F (+ M0+ radio) | 14,2 ko, 134 fichiers | BSP P-NUCLEO-WB55.Nucleo 1.0.8, STM32 WPAN 1.25.0, Utilities sequencer 1.12.1, Utilities tiny_lpm 1.4.2 |
| `WL_LoRaWAN_End_Node_LBM` | STM32CubeWL 1.6.0 | Cortex-M4 | 95,4 ko, 211 fichiers | BSP STM32WLxx_Nucleo 1.3.1, STM32 LoRaWAN 1.1.0, STM32 SubGHz_Phy 1.5.0, Utilities adv_trace 1.3.0, Utilities misc 1.1.2, Utilities timer 1.3.0, Utilities tiny_lpm 1.4.2 |

**Écart toléré.** Sans fichiers `.d`, fwsbom estime les composants faits d'en-têtes en suivant les
`#include`, sans évaluer les `#if`. Sur `WBA_BLE_HeartRate`, cette estimation ajoute `BSP Common`, que
des `#if CFG_BSP_ON_...` écartent à la compilation. L'écart est déclaré dans `examples.json`
(`estimate_extra`, avec sa raison) et toléré **seulement** dans ce mode ; avec les `.d`, le résultat
est exact et vérifié. Un composant manquant n'est jamais toléré.

### Les versions, comparées au SBOM de ST

26 des 28 packages contiennent un SBOM CycloneDX publié par ST (`sbom_cdx.json` à la racine). Le test
`test_versions_match_the_vendor_sbom` compare chaque version trouvée par fwsbom à celle que donne ST : 214
comparaisons sur les 40 exemples. C'est la vérification indépendante des versions.

Ce SBOM n'est pas toujours juste : dans plusieurs packages, il est en retard (ou en avance) sur les fichiers
qu'il décrit. Chaque écart a été vérifié dans les fichiers livrés (release notes, macros de version), puis
déclaré dans `examples.json` (`vendor_sbom_differences` du package). Un écart non déclaré fait échouer le
test, et un écart déclaré qui disparaît aussi.

| Package | Composant | Constat |
|---|---|---|
| F3 | STM32F3xx HAL Driver | SBOM de ST : 1.5.8 ; release notes et macros du pilote : 1.5.9 |
| F4 | STM32 USB Host Library | SBOM de ST : 3.5.4 ; release notes de la bibliothèque : 3.5.5 |
| F4 | STM32 USB Device Library | SBOM de ST : 2.11.5 ; release notes de la bibliothèque : 2.11.6 |
| L4 | BSP stmpe811 | SBOM de ST : 2.0.2 ; release notes du pilote : 2.0.3 |
| L5 | BSP STM32L5xx_Nucleo | SBOM de ST : 1.0.5 ; release notes du BSP : 1.0.4 |
| MP2 | BSP stpmic2l | SBOM de ST : 0.0.1 ; release notes du pilote : V1.0.0 |
| MP2 | Utilities CoproSync | SBOM de ST : 1.0.0 ; aucun numéro de version dans les fichiers de l'utilitaire |
| MP2 | Utilities ResourcesManager | SBOM de ST : 1.0.0 ; aucun numéro de version dans les fichiers de l'utilitaire |
| WBA | BSP STM32WBAxx_Nucleo | SBOM de ST : 1.2.2 ; release notes du BSP : 1.2.1 |
| WBA | Utilities sequencer | SBOM de ST : 1.12.0 ; release notes de l'utilitaire : 1.12.1 |

Un seul écart venait de fwsbom : FreeRTOS 10.2.1 (F7, L0) garde la macro `tskKERNEL_VERSION_NUMBER "V10.2.0"`,
que fwsbom lisait ; ST avait raison (voir les bugs ci-dessous).

### Les projets d'utilisateurs

Les exemples de ST sont propres : release notes présentes, code bien rangé. Un projet d'utilisateur, non.
La suite compile donc aussi de **vrais projets STM32CubeMX publiés sur GitHub**, figés sur un commit
(section `projects` de `examples.json`), et lance fwsbom **sur le dossier du projet**, comme un utilisateur.

Ce qui change par rapport aux exemples de ST :

- CubeMX copie les pilotes sans leurs release notes : versions lues dans les macros, bibliothèques USB de ST
  sans version ;
- la version du package vient du `.ioc` (`ProjectManager.FirmwarePackage`) ;
- le code généré (`Core/`, `USB_DEVICE/`, `LWIP/`, `FATFS/`) est celui de l'utilisateur ; seuls `Drivers/`,
  `Middlewares/`, `Utilities/` et les dossiers des composants détectés comptent comme code tiers ;
- les développeurs ajoutent leurs propres bibliothèques n'importe où (`Lib/littlefs`, `Lib/CherryUSB`,
  `Drivers/Dhara`) et leur propre code dans `Drivers/` ;
- quatre façons de construire : STM32CubeIDE, SW4STM32, Atollic TrueSTUDIO et CMake (CubeMX ≥ 6.11) ; du C++ ;
  le niveau d'optimisation du projet (sa première configuration, en général Debug) ;
- ce que le poste du développeur fournissait sans que le dépôt le dise : un système de fichiers insensible à
  la casse, des bibliothèques installées dans `/usr/include`, une chaîne de compilation d'une autre époque.

| Projet | Dépôt | MCU, outil | Package (`.ioc`) | Code tiers placé | Composants (hors HAL, CMSIS Device, newlib) |
|---|---|---|---|---|---|
| `USER_SmartPendant_F411` — Pendant de commande CNC : FreeRTOS, FatFs, USB Device | [nickshl/SmartPendant](https://github.com/nickshl/SmartPendant/tree/008bbd55427a) | Cortex-M4F, STM32CubeIDE | FW_F4 1.28.3 | 160,8 ko, 95 fichiers | CMSIS-Core 5.6, FatFs R0.12c, FreeRTOS-Kernel 10.3.1, STM32 USB Device Library |
| `USER_LCRMeter_F303` — LCR-mètre : FreeRTOS, FatFs, USB Device | [jankae/LCR](https://github.com/jankae/LCR/tree/397ef1dac9bc/software/LCRMeter) | Cortex-M4F, SW4STM32 | FW_F3 1.10.0 | 62,7 ko, 82 fichiers | CMSIS-Core 4.30, FatFs R0.11, FreeRTOS-Kernel 9.0.0, STM32 USB Device Library |
| `USER_TAStm32_F446` — Rejeu de manettes TAS : FatFs, USB Device et Host | [Ownasaurus/TAStm32](https://github.com/Ownasaurus/TAStm32/tree/be2d5e5605b1) | Cortex-M4F, TrueSTUDIO | FW_F4 1.25.0 | 65,3 ko, 76 fichiers | CMSIS-Core 5.1, FatFs R0.12c, STM32 USB Device Library, STM32 USB Host Library |
| `USER_ThreadX_Blinky_H563` — Tutoriel ThreadX | [PRTechTalk/STM32](https://github.com/PRTechTalk/STM32/tree/99fa9e6b3c9a/1_ThreadX_Blinky) | Cortex-M33, STM32CubeIDE | FW_H5 1.2.0 | 14,1 ko, 65 fichiers | CMSIS-Core 5.6, Eclipse ThreadX 6.2.0 |
| `USER_QSPI_FatFs_MSC_F746` — Clé USB sur flash QSPI : FatFs, USB Device MSC | [SergeyLadanov/STM32F746-DISCO_QSPI_FATFS_USB-MSC](https://github.com/SergeyLadanov/STM32F746-DISCO_QSPI_FATFS_USB-MSC/tree/67cb3fec1ef9) | Cortex-M7, STM32CubeIDE | FW_F7 1.16.2 | 56,2 ko, 76 fichiers | CMSIS-Core 5.1, Dhara, FatFs R0.12c, STM32 USB Device Library |
| `USER_PocketTrustee_L443` — Coffre de clés matériel : FreeRTOS | [PocketTrustee/PocketTrustee](https://github.com/PocketTrustee/PocketTrustee/tree/6fccec6ce153) | Cortex-M4F, CMake (STM32CubeMX) | FW_L4 1.18.2 | 51,0 ko, 184 fichiers | CMSIS-Core 5.3, CherryUSB 1.5.2, FreeRTOS-Kernel 10.3.1, STM32 Cryptographic Library 4.0.3, littlefs 2.11 |
| `USER_MESC_F407` — Contrôleur de moteur MESC, carte DASH : FreeRTOS, lwIP, FatFs, USB Device | [davidmolony/MESC_Firmware](https://github.com/davidmolony/MESC_Firmware/tree/b28d97433e24/DASH_F407VET6) | Cortex-M4F, STM32CubeIDE | FW_F4 1.27.1 | 189,0 ko, 226 fichiers | BSP lan8742, CMSIS-Core 5.1, FatFs R0.12c, FreeRTOS-Kernel 10.3.1, lwIP 2.1.2, STM32 USB Device Library |
| `USER_TNC4_L4P5` — Modem radio amateur TNC4 : FreeRTOS, USB Device, DSP, C++ | [mobilinkd/tnc4-firmware](https://github.com/mobilinkd/tnc4-firmware/tree/5385cc75c6dc) | Cortex-M4F, CMake (STM32CubeMX) | FW_L4 1.18.0 | 64,7 ko, 1 905 fichiers | Blaze 3.8, Boost 1.83.0, CMSIS-Core 5.3, CMSIS-DSP 1.5.3, FreeRTOS-Kernel 10.3.1, STM32 USB Device Library, libstdc++ |
| `USER_LwIP_FreeRTOS_F429` — Serveur lwIP + FreeRTOS, NUCLEO-F429ZI | [DutchEngineer/STM32F429_NUCLEO_LWIP_FREERTOS](https://github.com/DutchEngineer/STM32F429_NUCLEO_LWIP_FREERTOS/tree/7f0a6826397d) | Cortex-M4F, TrueSTUDIO, GCC 7.3 | FW_F4 1.14.0 | 91,1 ko, 137 fichiers | CMSIS-Core 4.30, FreeRTOS-Kernel 8.2.3, lwIP 1.5.0 |

Les 9 projets représentent 755 ko de code tiers dans les binaires, couvert à **100 %** par le SBOM.
Pour les deux dont le package a un SBOM publié par ST (L4 1.18.2, F4 1.28.3), les versions comparables
(HAL, FreeRTOS) concordent avec lui.

**Déclarations par projet** (dans `examples.json`, chacune avec sa raison) :

- `unidentified` : du code tiers qu'aucun détecteur ne peut nommer, sorti du contrôle. fwsbom le liste parmi
  les objets non attribués. Cas : le pilote W25Q128 de Florian Savard copié dans `Drivers/` (F746), les
  pilotes de carte de l'auteur rangés dans `Drivers/Board` (LCR) ;
- `cflags` : une option de compilation propre au projet, sans effet sur les composants. Cas : LCR définit des
  fonctions `inline` C99 sans définition externe, que GCC 13 n'intègre plus ; `-fgnu89-inline` rétablit
  l'ancien comportement ;
- `case_aliases` : un lien symbolique qui reproduit sous Linux un système de fichiers insensible à la casse.
  Cas : MESC inclut « DASH/MESCinterface.h » alors que le dossier s'appelle « Dash » ; sous Windows, où
  l'auteur compile, c'est le même dossier ;
- `compiler` : la chaîne de compilation de l'époque du projet, parmi celles de la section `compilers` (URL et
  empreinte SHA-256). Cas : le lwIP du package F4 1.14.0 (F429) ne compile pas avec le newlib 4.x des chaînes
  actuelles (`lwip_select` y voit deux types `fd_set`) ; il est compilé avec la GNU Arm Embedded 7-2018-q2
  (GCC 7.3, newlib 3.0), celle de TrueSTUDIO 9. Arm ne publie pour cette archive qu'un MD5 : le SHA-256
  d'`examples.json` a été calculé au premier téléchargement, dont le MD5 (`299ebd3f…`) est celui d'Arm ;
- `system_headers`, `apt`, `header_downloads` : des bibliothèques d'en-têtes que le développeur a installées
  sur son poste, hors du dépôt. Cas : TNC4 utilise **Boost** (`/usr/include/boost`, installé par la CI avec le
  paquet `libboost-dev`) et **Blaze** (lien `blaze/blaze -> /usr/include/blaze` dans le dépôt ; pas de paquet
  Ubuntu : `fetch_cube.py` télécharge l'archive officielle `blaze-3.8.tar.gz`, vérifie son SHA-256 et la
  range dans `cube/USER_TNC4_L4P5.headers/`, hors du projet). La suite ne donne au compilateur que ces
  dossiers, pas tout `/usr/include` ;
- `outside_dependencies` : les composants lus hors du projet. fwsbom les trouve grâce aux fichiers `.d` ; en
  estimation par `#include`, il ne peut pas les voir, et la suite le tolère pour eux seuls.

### Les tests, pour chaque exemple

| Test | Échoue si… |
|---|---|
| `test_build_outputs` | la compilation n'a pas produit `firmware.elf`, `firmware.map` et les fichiers `.d` |
| `test_expected_file_is_committed` | l'exemple n'a pas encore de fichier de référence (voir « Ajouter un exemple ») |
| `test_sbom_matches_binary_with_depfiles` | avec les fichiers `.d` : du code fournisseur placé dans le binaire n'est couvert par aucun composant, un fichier utilisé par le compilateur n'est couvert par aucun composant, un composant est déclaré présent sans rien livrer, ou la liste diffère de la référence |
| `test_sbom_matches_binary_with_include_estimate` | la même chose, sans fichiers `.d` (fwsbom suit alors les `#include`) |
| `test_cyclonedx_schema` | le fichier CycloneDX n'est pas valide selon le schéma officiel 1.5 |
| `test_cyclonedx_components_and_versions` | les composants ou les versions du **fichier CycloneDX** diffèrent de la référence ; newlib ou libgcc n'ont pas de version |
| `test_cyclonedx_package` | le package STM32Cube de l'exemple (nom et version de `examples.json`) manque |
| `test_cyclonedx_entries_are_consistent` | `bom-ref` en double, dépendances incomplètes, version différente dans le purl ou le CPE, composant non lié gardé malgré `--linked-only`, composant sans preuve (`fwsbom:evidence`) |
| `test_versions_match_the_vendor_sbom` | une version diffère du SBOM publié par ST sans que l'écart soit déclaré et justifié (voir plus haut) ; ignoré si le package n'a pas de SBOM |
| `test_relative_and_absolute_package_path_agree` | `fwsbom cube/F4 ...` et `fwsbom /chemin/absolu/cube/F4 ...` ne donnent pas le même SBOM |

### Bugs trouvés par cette suite

Chacun a été corrigé dans fwsbom et a reçu son test unitaire.

| Trouvé sur | Problème | Corrigé dans |
|---|---|---|
| F4 | Avec un chemin relatif (`fwsbom cubef4 ...`), les composants faits d'en-têtes ou inclus (CMSIS, BSP Common, Fonts) disparaissaient du SBOM | 0.4.0+stm32.3 |
| H7, L4, G0 | Version du package fausse sur les versions correctives : `Patch="FW.H7.1.13.1"` était ignoré, le SBOM disait 1.13.0 | 0.4.0+stm32.4 |
| U5 | Release notes récentes en minuscule (`v1.2.2 / 21-Jan-2022`) : la version du compilateur IAR (`V8.32.3`) était lue à la place | 0.4.0+stm32.4 |
| U5 | Eclipse ThreadX USBX non détecté (8 ko non attribués) ; FileX et LevelX ajoutés au passage | 0.4.0+stm32.4 |
| U5, G4 | Bibliothèque USB-PD de ST absente ; son archive précompilée `USBPDCORE_*.a` apparaissait comme un fichier anonyme | 0.4.0+stm32.4 |
| WB | Pile sans fil `STM32_WPAN` non détectée (5 ko) ; `STM32_BLE` (WB0) ajoutée | 0.4.0+stm32.5 |
| WB | `Utilities/lpm/tiny_lpm` et `Utilities/sequencer` (un niveau plus bas que les autres `Utilities`) non détectés | 0.4.0+stm32.5 |
| WL | Piles LoRaWAN et SubGHz_Phy de ST non détectées | 0.4.0+stm32.5 |
| U0 | ST n'a pas mis à jour la macro de version de la HAL (1.0.0) ni de CMSIS Device (1.2.0) dans le package 1.3.0 : fwsbom recopiait ces versions périmées. Les release notes du pilote font maintenant foi, et le SBOM cite les deux sources | 0.4.0+stm32.5 |
| WL | Release notes LoRaWAN et SubGHz_Phy encodées en **UTF-16** : lues comme du texte illisible, les deux piles (85 ko) manquaient | 0.4.0+stm32.6 |
| WL | Dossier Sigfox réduit à sa documentation, compté « ? » au lieu de « non lié », donc gardé par `--linked-only` | 0.4.0+stm32.6 |
| WB0 | HAL et CMSIS Device des familles à un seul `x` (`stm32wb0x_hal.c`) non détectés (7,6 ko) | 0.4.0+stm32.6 |
| MP1 | OpenAMP, libmetal et l'intégration OpenAMP de ST non détectés (5,4 ko) | 0.4.0+stm32.6 |
| MP2 | Utilitaires de ST sans release notes (CoproSync, ResourcesManager) absents | 0.4.0+stm32.6 |
| H7RS | Estimation par `#include` : `<unistd.h>` résolu vers un fichier de test Windows de lwIP, qui incluait `<io.h>`, résolu vers le BSP : composant en trop | 0.4.0+stm32.6 |
| F7, L0 (SBOM de ST) | FreeRTOS 10.2.1 garde `tskKERNEL_VERSION_NUMBER "V10.2.0"` dans `task.h` : fwsbom annonçait 10.2.0. L'en-tête « FreeRTOS Kernel V10.2.1 » fait maintenant foi | 0.4.0+stm32.7 |
| Projet utilisateur (PocketTrustee) | **CherryUSB** (pile USB tierce) prise pour la bibliothèque USB de ST : son fichier `usbd_core.c` déclenchait le détecteur de repli. Le SBOM annonçait un composant ST absent et oubliait CherryUSB 1.5.2. Le repli exige maintenant la mention « STMicroelectronics », et CherryUSB est détecté | 0.4.0+stm32.8 |
| Projet utilisateur (F746) | **Dhara** (gestion de flash NAND, 3,5 ko) absent du SBOM | 0.4.0+stm32.8 |
| Projet utilisateur (LCR, F3 1.10) | **CMSIS-Core 4.30** non détecté : pas de `cmsis_version.h` avant CMSIS 5.1, la version est dans `core_cm4.h` | 0.4.0+stm32.8 |
| Projet utilisateur (PocketTrustee) | Bibliothèque crypto de ST (X-CUBE-CRYPTOLIB 4.0.3) listée sous le nom de son archive `libSTM32Cryptographic_CM4.a` | 0.4.0+stm32.8 |
| Démo (SmartPendant) et projets C++ | `libstdc++` (bibliothèque C++ de GCC) liée au binaire mais absente du SBOM | 0.4.0+stm32.9 |
| Projet utilisateur (MESC) | Pilote du PHY Ethernet `lan8742` copié par CubeMX sans ses release notes dans `Drivers/BSP/Components` : absent du SBOM. Un composant BSP d'ST sans release notes est maintenant listé sans version | 0.4.0+stm32.10 |
| Projet utilisateur (TNC4) | Bibliothèques d'en-têtes C++ prises **hors du projet** (Boost dans `/usr/include`, Blaze) : invisibles. fwsbom remonte maintenant depuis chaque fichier lu hors du projet (fichiers `.d`) jusqu'au fichier de version de la bibliothèque. Boost et Blaze sont détectés | 0.4.0+stm32.10 |
| Projet utilisateur (TNC4) | **CMSIS-DSP** livrée en archive (`libarm_cortexM4lf_math.a`) listée sous le nom de l'archive, sans version, et `arm_math.h` dans aucun composant. Version lue dans `arm_math.h` (1.5.3) | 0.4.0+stm32.10 |
| Projet utilisateur (TNC4) | Constructeur : le binaire `tnc4-firmware.elf` écarté parce que son nom finit par `firmware.elf`, le nom de la copie de travail | 0.4.0+stm32.10 |
| 12 exemples de ST (F0 à MP13), premier passage de la CI | Le dossier CMSIS-DSP des packages contient une suite de tests avec son propre `main.c`, de même nom que celui de l'exemple : `main.o` ne pouvait être attribué, et CMSIS-DSP (inutilisée) sortait « ? », gardée par `--linked-only`. À égalité de noms, les fichiers `.d` disent maintenant quel fichier a été compilé ; et `arm_math.h` ne compte comme CMSIS-DSP que dans un dossier DSP | 0.4.0+stm32.10 |
| G5 | Packages STM32Cube 2 non reconnus : HAL2 (`HAL_VERSION_MAIN`), packs `.pdsc`, `part_drivers/`, release notes sans « V » (`2.1.1 / 13-March-2026`) où seule la version d'IAR (`V9.60.3`) était lue, version du package dans le `sbom_cdx.json` de ST | 0.4.0+stm32.7 |

### Le constructeur (`tools/ci/build_cubeide.py`)

Il compile un projet sans l'IDE, comme sa configuration Release :

- formats : **STM32CubeIDE**, **System Workbench / SW4STM32** (F0, F1, F2, F3, F7, L0, L1), **Atollic
  TrueSTUDIO** (projets utilisateurs anciens) et **CMake**
  (STM32Cube 2, G5 : préréglage « release » de l'exemple, générateur « Unix Makefiles » pour garder les
  fichiers `.d`, que Ninja supprime après lecture) ;
- cœur, FPU, ABI flottante et jeu d'instructions lus dans le `.cproject` : Cortex-M0, M0+, M3, M4, M7,
  M33, M55 et Cortex-A7 ; option `-mcmse` des projets TrustZone sécurisés ;
- sources : fichiers liés, **dossiers liés** avec les exclusions du `.cproject`, fichiers du projet ;
  chemins Eclipse `PARENT-n-PROJECT_LOC`, `${PARENT-n-PROJECT_LOC}`, `PARENT-n-PARENT_LOC` (relatif au
  dossier virtuel du lien) et variables du projet ;
- seulement les « dossiers sources » déclarés dans le `.cproject` (un projet utilisateur y exclut ses tests
  sur PC ou ses modules inutilisés) ; chemins d'include vers un dossier lié résolus ;
- C et C++ (`g++`, options C++ du projet) ; defines passés comme le ferait l'IDE (SW4STM32 et TrueSTUDIO
  retirent les guillemets, comme un shell ; STM32CubeIDE les garde) ; options libres du projet
  (`-fpermissive`…) ;
- niveau d'optimisation : `-Os` pour les exemples de ST, celui du projet pour un projet d'utilisateur ;
- CMake : préréglage RelWithDebInfo ou Release, héritage des préréglages résolu, `-g` ajouté en fin de ligne
  par un lanceur (le Release de STM32CubeMX force `-g0`) ;
- fichiers assembleur avec leurs propres defines et chemins d'include (options « assembler » du
  `.cproject`), et `.s` passés au préprocesseur, comme CubeIDE ;
- script de liens lu dans le `.cproject` ; bibliothèques précompilées liées en groupe (elles peuvent
  dépendre l'une de l'autre, comme la pile BLE et la couche liaison du WBA) ; `nosys.specs` en repli pour
  les projets sans `syscalls.c`.

La CI utilise la **chaîne officielle Arm GNU Toolchain 13.3** (empreinte SHA-256 vérifiée), celle dont
dérive la chaîne « GNU Tools for STM32 » de STM32CubeIDE. Le paquet `gcc-arm-none-eabi` d'Ubuntu fournit
le `stdint.h` de GCC au lieu de celui de newlib, ce que la cryptolib du STM32WB0 ne prévoit pas.

### Lancer la suite en local

Il faut Linux (ou WSL) avec arm-none-eabi-gcc, git et Python 3.9+. Utiliser la chaîne officielle d'Arm,
comme la CI : celle d'Ubuntu (`gcc-arm-none-eabi`) échoue sur WB0 et n'est pas vérifiée sur les autres.

```bash
# chaîne Arm : https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads, dossier bin/ dans le PATH
pip install "cyclonedx-python-lib[json-validation]"     # pour le test du schéma (sinon : ignoré)
pip install "cmake>=3.30"                               # pour les exemples STM32Cube 2 (G5)
python3 tools/ci/fetch_cube.py cube F4_SSL_Server        # récupère cube/F4 pour cet exemple
FWSBOM_EXAMPLES=F4_SSL_Server python3 -m unittest -v tests/integration/test_stm32_builds.py
```

Un exemple dont le package n'a pas été récupéré est ignoré (`skipped`), sans échec ; sans compilateur ARM,
toute la suite l'est. `fetch_cube.py` accepte plusieurs exemples d'un même package.

| Variable | Rôle | Défaut |
|---|---|---|
| `FWSBOM_EXAMPLES` | Exemples à lancer, séparés par des virgules | tous (sauf ceux marqués `pending`) |
| `FWSBOM_CUBE` | Dossier qui contient les packages (`cube/F4`, `cube/H7`…) | `cube` |
| `FWSBOM_BUILD` | Dossier des compilations (réutilisées d'un lancement à l'autre) | `build-integration` |
| `FWSBOM_UPDATE=1` | Réécrire les fichiers de référence à partir de ce lancement | non |
| `FWSBOM_SYSTEM_INCLUDE` | Où prendre les `system_headers` d'un projet (Boost pour TNC4) quand ils ne sont pas dans `/usr/include` | `/usr/include` |

Pour recompiler, supprimer `build-integration/<exemple>/`. Un projet utilisateur se récupère de la même
façon : `python3 tools/ci/fetch_cube.py cube USER_SmartPendant_F411`. Pour un projet qui demande une autre
chaîne (`compiler`), mettre celle-ci en tête du `PATH` ; pour TNC4, installer Boost (`libboost-dev`) ou
pointer `FWSBOM_SYSTEM_INCLUDE` vers un dossier qui contient `boost/`.

### Dans la CI GitHub

Dans [`.github/workflows/test.yml`](../.github/workflows/test.yml), le job `examples` lit
`tests/integration/examples.json` et en fait la matrice du job `stm32-integration` : un job par exemple
actif, en parallèle (`stm32 F4_SSL_Server`, `stm32 H7_SSL_Server`…), avec la chaîne de compilation
demandée par l'exemple (`compiler`, Arm GNU Toolchain 13.3 par défaut, empreinte vérifiée) et ses paquets
système (`apt`). Chaque package récupéré et chaque chaîne sont mis en cache. Pour chaque exemple, la page du run propose en téléchargement (« Artifacts ») le SBOM CycloneDX, le
fichier `.map` et, pour un nouvel exemple, la référence générée.

Le journal affiche une ligne de bilan par mode :

```
[H7_SSL_Server | auto] 343 vendor files used, 305395 bytes placed, 305395 covered by 15 linked components
```

« 305395 bytes placed, 305395 covered » : tous les octets de code fournisseur du binaire appartiennent à un
composant du SBOM.

### Ajouter un exemple

1. Ajouter une entrée dans `tests/integration/examples.json` : nom, package, chemin du dossier qui
   contient `.project` et `.cproject` (ou `CMakePresets.json` pour un exemple STM32Cube 2 :
   `examples/.../<carte>/cmake`). Pour une nouvelle famille, ajouter aussi le package (dépôt GitHub de
   ST, tag, nom et version attendus, cœur). Le workflow n'a pas à être modifié.
2. Pousser. Le test `test_expected_file_is_committed` échoue et la référence générée (`<exemple>.json`)
   est jointe au run.
3. **Relire** cette référence : chaque version doit correspondre aux release notes ou aux en-têtes du
   composant. Puis la copier dans `tests/integration/` et pousser à nouveau. Si le test de comparaison au
   SBOM de ST signale un écart, vérifier les fichiers livrés : corriger fwsbom s'il se trompe, sinon
   déclarer l'écart et son constat dans `vendor_sbom_differences` du package.

Si l'exemple ne passe pas encore, ajouter `"pending": "raison"` à son entrée : il reste documenté sans
bloquer la CI (aucun exemple n'est dans ce cas aujourd'hui).

### Quand une référence change

Si une modification de fwsbom change volontairement le résultat, régénérer les références avec
`FWSBOM_UPDATE=1`, puis relire le diff de `tests/integration/*.json` avant de committer.

## Tests unitaires

```bash
python -m unittest discover -s tests -v
```

- `tests/test_fwsbom.py` : détecteurs de composants, CycloneDX, ligne de commande (projet d'origine) ;
- `tests/test_scan.py` : recherche de CVE dans le NVD, avec des réponses simulées ;
- `tests/test_stm32.py` : règles propres au fork, chacune reproduisant un cas vu sur de vraies sources ST
  ou un vrai `.map` (lignes `LOAD`, `md5.c` en double, polices incluses par `#include`, CMSIS en en-têtes,
  LTO, chemin relatif, version corrective du package, release notes en minuscule, macro de version
  périmée, USBX/FileX/LevelX, USB-PD, WPAN/BLE, LoRaWAN, `Utilities` imbriqués ou sans release notes,
  fichiers UTF-16, familles à un seul `x`, OpenAMP, composant sans code, en-têtes système, arborescence
  STM32Cube 2, version FreeRTOS de l'en-tête, pilote BSP sans release notes, bibliothèques d'en-têtes hors
  du projet (Boost, Blaze), CMSIS-DSP précompilée…).

Ils tournent dans la CI sur Linux et Windows, avec Python 3.10 et 3.13.

## Ce que la suite ne couvre pas

- STM32V8 (pas de package public) et la partie Linux des MPU.
- Pour les familles à deux images, une seule des deux est compilée ; les projets double cœur (H745/H747,
  WL55 double cœur, MP1 Cortex-A7) ne sont testés que par leur partie Cortex-M seule.
- Les projets Keil ou IAR (`.map` d'un autre éditeur de liens) ne sont pas pris en charge.
- La LTO n'est testée qu'avec un `.map` simulé.
- `--scan` n'est testé qu'avec des réponses NVD simulées.
