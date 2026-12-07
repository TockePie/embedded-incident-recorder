#ifndef AO_ALL_H_
#define AO_ALL_H_

#include "ao_signals.h"

void ImuAO_ctor(void);
void StorageAO_ctor(void);
void ControllerAO_ctor(void);
void CameraAO_ctor(void);
void ConsoleAO_ctor(void);
void LedAO_ctor(void);
void HealthAO_ctor(void);

void App_StartQp(void);

#endif /* AO_ALL_H_ */
