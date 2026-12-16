typedef struct
{
uint8_t	percent;          	//battery remain percent
float voltage;
float current;
bool charging;
uint32_t Fresh_Seq;     /* Sec.53 accepted BMS frame seq, 0=never */
uint32_t Fresh_RecvCyc; /* handler-accept CYCCNT proxy */
int Fresh_VoltCv;       /* centivolts, quality UNTRUSTED_NO_CRC */
} BMS_TypeDef;

extern BMS_TypeDef bms;
void BMS_Init(void);
void BMS_Debug(bool enable);
uint8_t BMS_Read_Percent(void);
uint8_t BMS_Ready(void);
void BMS_GetValue(void);
uint16_t BMS_Serial_Handler(uint8_t* rx_data, uint16_t len);
void BMS_Show_Value(void);
uint8_t BMS_Read_Voltage(void);
